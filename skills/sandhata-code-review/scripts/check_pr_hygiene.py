#!/usr/bin/env python3
"""Flag hard-coded secrets and forbidden files (.env, keys, ...) in what a change adds.

Standard library only. Run from the repository root.

  check_pr_hygiene.py --base origin/main      # the branch's changes since it left main
  check_pr_hygiene.py --staged                # what is staged for the next commit
  check_pr_hygiene.py --all                   # every tracked file (audit)
  add --json for machine-readable output

Prints one `path:line  [BLOCKER] ...` per finding, with secret values masked.
Exit code: 0 = clean, 1 = findings, 2 = usage or git error.
A line containing `secret-scan: allow` is skipped (for documented test fixtures only).

An env file that a repository keeps on purpose, with no secrets in it, can be listed with its exact
path in `.sandhata/allowed-env-files` (one per line, `#` starts a comment). The list counts once it
is committed. The contents are still scanned, also values without quotes. Keys can't be listed.
"""

from __future__ import annotations

import argparse
import errno
import fnmatch
import itertools
import json
import math
import os
import re
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import PurePosixPath

ALLOW_MARKER = "secret-scan: allow"

# File names that must never be committed. Matched against the base name, case-insensitively.
FORBIDDEN_FILES = [
    ".env",
    ".env.*",
    "*.env",
    ".envrc",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "*.keystore",
    "*.ppk",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    "credentials",
    "credentials.json",
    "credentials*.json",
    "client_secret*.json",
    "service-account*.json",
    "*serviceaccount*.json",
    "*.tfstate",
    "*.tfstate.*",
    "terraform.tfvars",
    "kubeconfig",
    ".kube/config",
    ".npmrc",
    ".pypirc",
    ".netrc",
    ".git-credentials",
    "secrets.yaml",
    "secrets.yml",
    "secrets.json",
]
# Templates that are expected to be committed (with placeholder values only).
ALLOWED_FILES = [
    ".env.example",
    ".env.sample",
    ".env.template",
    ".env.dist",
    "*.env.example",
    "*.pub",
]

# Env files that a repository keeps on purpose: the only forbidden names that it can allow.
ALLOW_LIST = ".sandhata/allowed-env-files"
ENV_FILES = [".env", ".env.*", "*.env"]
ENV_VALUE = re.compile(r"""^\s*(?:export\s+)?([\w.\-]+)\s*=\s*([^"'\s#][^\s]*)""")

PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "Private key",
        re.compile(
            r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY"
        ),
    ),
    ("Service-account private key", re.compile(r'"private_key"\s*:\s*"-----BEGIN')),
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    (
        "GitHub token",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})\b"),
    ),
    ("GitLab token", re.compile(r"\bglpat-[A-Za-z0-9_\-]{20,}\b")),
    ("Slack token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b")),
    ("Stripe key", re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b")),
    ("Cal.com key", re.compile(r"\bcal_(?:live|test)_[A-Za-z0-9]{16,}\b")),
    ("Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}\b")),
    (
        "OpenAI key",
        re.compile(
            r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_\-]{20,}T3BlbkFJ[A-Za-z0-9_\-]{20,}\b|\bsk-proj-[A-Za-z0-9_\-]{40,}\b"
        ),
    ),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("Twilio key", re.compile(r"\bSK[0-9a-fA-F]{32}\b")),
    ("SendGrid key", re.compile(r"\bSG\.[A-Za-z0-9_\-]{22}\.[A-Za-z0-9_\-]{43}\b")),
    ("npm token", re.compile(r"\bnpm_[A-Za-z0-9]{36}\b")),
    ("Azure storage key", re.compile(r"AccountKey=[A-Za-z0-9+/=]{40,}")),
    (
        "JWT",
        re.compile(
            r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"
        ),
    ),
    (
        "Password in URL",
        re.compile(r"\b[a-z][a-z0-9+.\-]*://([^/\s:@'\"`]+):([^@\s'\"`/]{3,})@"),
    ),
]
# Documentation placeholders and local-dev defaults, not secrets.
PLACEHOLDER_PASSWORDS = {
    "password",
    "passwd",
    "pass",
    "pwd",
    "secret",
    "changeme",
    "pw",
}
MIN_DISTINCT = (
    8  # a real key has many distinct characters; "sk_test_xxxxxxxx" or "0000…" does not
)
ASSIGNMENT = re.compile(
    r"""(?ix)
    \b[\w.\-]*(?:secret|passw(?:or)?d|pwd|api[_\-]?key|apikey|access[_\-]?key|auth[_\-]?token|token|private[_\-]?key)[\w\-]*
    ["']?\s*(?::=|=|:)\s*
    ["']([^"'\s]{12,})["']
    """
)
PLACEHOLDER = re.compile(
    r"(?i)example|sample|dummy|placeholder|changeme|change_me|your[_\-]|xxx|\*\*\*|<[^>]*>|\$\{|\{\{|%\(|"
    r"^secret:|os\.environ|getenv|process\.env|redacted|test[_\-]?(?:key|secret|token)|fake|not[_\-]?a[_\-]?secret"
)


@dataclass
class Finding:
    path: str
    line: int
    kind: str
    detail: str
    severity: str = "BLOCKER"


# Binary and other hidden files are scanned last, smallest first, up to these limits (bytes and
# seconds). So they can't use up the time of the hook that runs this, and stop the main scan.
HIDDEN_LIMIT = 20_000_000
# The old versions of these files: git prints their lines too, but only the new ones are scanned.
HIDDEN_OLD_LIMIT = 60_000_000
HIDDEN_SECONDS = 10


class OutOfTime(Exception):
    """The time ran out in this file (None: can't tell which)."""

    def __init__(self, path: str | None) -> None:
        super().__init__(path)
        self.path = path


def native(text: str) -> str | bytes:
    """A name from git() as the system wants it. It may not be valid UTF-8, except on Windows."""
    return text if os.name == "nt" else text.encode("utf-8", errors="surrogateescape")


def readable(text: str) -> str:
    """For messages: a byte that isn't UTF-8 is shown as `\\xe9`."""
    raw = text.encode("utf-8", errors="surrogateescape")
    return raw.decode("utf-8", errors="backslashreplace")


def git(*args: str, data: str = "") -> str:
    """Output of a git command, with its line breaks as they are. Bytes that aren't UTF-8 are kept
    (surrogateescape), so that a name from git still names the same file."""
    try:
        out = subprocess.run(
            ["git", *map(native, args)],
            check=True,
            capture_output=True,
            input=data.encode(),
        ).stdout
    except subprocess.CalledProcessError as exc:
        error = exc.stderr.decode("utf-8", errors="replace").strip()
        sys.stderr.write(f"git {' '.join(args)} failed: {error}\n")
        sys.exit(2)
    return out.decode("utf-8", errors="surrogateescape")


def mask(value: str) -> str:
    return f"{value[:4]}…{value[-4:]}" if len(value) > 10 else "…"


def entropy(value: str) -> float:
    counts = {c: value.count(c) for c in set(value)}
    return -sum(n / len(value) * math.log2(n / len(value)) for n in counts.values())


def is_forbidden(path: str) -> bool:
    name = PurePosixPath(path).name.lower()
    full = path.lower()
    if any(fnmatch.fnmatch(name, pat) for pat in ALLOWED_FILES):
        return False
    return any(
        fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(full, f"*/{pat}") or full == pat
        for pat in FORBIDDEN_FILES
    )


def _quoted(m: re.Match[str]) -> str:
    value = m[2].replace('"', "").replace("'", "")
    return f'{m[1]}="{value}"'


def allowed_env_files(rev: str) -> set[str]:
    """The env files that the repository allows at this commit."""
    out = subprocess.run(
        ["git", "show", f"{rev}:{ALLOW_LIST}"],
        capture_output=True,
        encoding="utf-8",
        errors="surrogateescape",
    )
    lines = out.stdout.splitlines() if out.returncode == 0 else []
    paths = (line.split("#", 1)[0].strip() for line in lines)
    return {
        p
        for p in paths
        if any(fnmatch.fnmatch(PurePosixPath(p).name.lower(), e) for e in ENV_FILES)
    }


def scan_line(path: str, lineno: int, text: str) -> list[Finding]:
    if ALLOW_MARKER in text:
        return []
    found: list[Finding] = []
    for kind, pattern in PATTERNS:
        m = pattern.search(text)
        if not m:
            continue
        if kind == "Password in URL":
            user, secret = m.group(1), m.group(2)
            if (
                secret.lower() in PLACEHOLDER_PASSWORDS
                or secret == user
                or PLACEHOLDER.search(secret)
            ):
                continue
        else:
            secret = m.group(0)
            if (
                kind not in ("Private key", "Service-account private key")
                and len(set(secret.split("_")[-1])) < MIN_DISTINCT
            ):
                continue
        found.append(
            Finding(
                path, lineno, f"Hard-coded secret ({kind})", f"value {mask(secret)}"
            )
        )
    if not found:
        m = ASSIGNMENT.search(text)
        if m:
            value = m.group(1)
            looks_random = (
                re.search(r"[A-Za-z]", value)
                and re.search(r"\d", value)
                and entropy(value) >= 3.0
            )
            if looks_random and not PLACEHOLDER.search(value):
                found.append(
                    Finding(
                        path,
                        lineno,
                        "Hard-coded secret (credential assignment)",
                        f"value {mask(value)}",
                    )
                )
    return found


def _unquote(name: str) -> str:
    """The name in a `+++ ` line. Git quotes one with a special character, as C does."""
    name = name.rstrip("\t")  # git adds one to a name with a space
    if not name.startswith('"'):
        return name
    known = {
        "a": "\a",
        "b": "\b",
        "f": "\f",
        "n": "\n",
        "r": "\r",
        "t": "\t",
        "v": "\v",
    }
    return re.sub(
        r"\\([0-7]{3}|.)",
        lambda m: chr(int(m[1], 8)) if len(m[1]) == 3 else known.get(m[1], m[1]),
        name[1:-1],
    )


def added_lines(
    diff: str, end: float | None = None, seen: set[str] | None = None
) -> Iterator[tuple[str, int, str]]:
    """(path, new line number, text) of every added line in a unified diff (-U0). Adds the path of
    each file in the diff to `seen`.

    Raises OutOfTime when the clock reaches `end`: one file can have millions of lines."""
    path, lineno = None, 0
    old = new = 0  # lines left in this hunk: until then, nothing is a header
    for raw in diff.split("\n"):  # splitlines() also splits at a form feed and others
        if old > 0 or new > 0:
            if end is not None and time.monotonic() >= end:
                raise OutOfTime(path)
            if raw.startswith("+"):
                if path is not None:
                    yield path, lineno, raw[1:]
                new -= 1
                lineno += 1
            elif raw.startswith("-"):
                old -= 1
            elif raw.startswith(" ") or not raw:
                # context; git may drop the space of an empty line
                old, new, lineno = old - 1, new - 1, lineno + 1
        elif raw.startswith("+++ "):
            target = _unquote(raw[4:])
            path = None if target == "/dev/null" else re.sub(r"^b/", "", target)
            if seen is not None and path is not None:
                seen.add(path)
        elif m := re.match(r"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", raw):
            old, lineno, new = int(m[1] or 1), int(m[2]), int(m[3] or 1)


def _range(args: argparse.Namespace) -> list[str]:
    return ["--cached"] if args.staged else [f"{args.base}...{args.head}"]


def collect(
    args: argparse.Namespace,
) -> tuple[list[str], Iterator[tuple[str, int, str]]]:
    """The files to check, and (path, line number, text) of the lines to check."""
    if args.all:
        files = [f for f in git("ls-files", "-z").split("\0") if f]
        return files, _all_lines(files)
    rng = _range(args)
    files = [
        f
        for f in git("diff", "--name-only", "-z", "--diff-filter=ACMRT", *rng).split(
            "\0"
        )
        if f
    ]
    # The hidden files last, so that their limits never cost a normal line.
    return files, itertools.chain(added_lines(_diff(rng)), hidden_lines(rng))


def _all_lines(files: list[str]) -> Iterator[tuple[str, int, str]]:
    for f in files:
        try:
            with open(native(f), encoding="utf-8", errors="ignore") as fh:
                for i, text in enumerate(fh, 1):
                    yield f, i, text.rstrip("\n")
        except (IsADirectoryError, FileNotFoundError):
            continue
        except OSError as exc:
            # Some systems say so if they can't have a file with this name.
            if exc.errno not in (errno.EILSEQ, errno.EINVAL):
                raise


def _diff(rng: list[str], *options: str, paths: list[str] | None = None) -> str:
    return git(
        *("--literal-pathspecs", "-c", "core.quotePath=false"),
        # On a Mac, git would change `e` + accent in `paths` into one character.
        *("-c", "core.precomposeUnicode=false", "diff", "-U0"),
        *("--no-color", "--no-ext-diff", "--no-textconv", "--diff-filter=ACMRT"),
        *("--src-prefix=a/", "--dst-prefix=b/", *options, *rng, "--", *(paths or [])),
    )


def hidden_lines(rng: list[str]) -> Iterator[tuple[str, int, str]]:
    """Added lines of the changed files that a normal diff shows no lines for: binary files, and
    what .gitattributes marks as -diff. Names on stderr what is over the limits."""
    end = time.monotonic() + HIDDEN_SECONDS
    files = _hidden_files(rng)
    order = {path: i for i, (_new, _old, path) in enumerate(files)}
    todo, left = [], []
    seen: set[str] = set()
    total = total_old = 0
    for new, old, path in sorted(files, key=lambda f: f[0] + f[1]):
        if total + new > HIDDEN_LIMIT or total_old + old > HIDDEN_OLD_LIMIT:
            left.append(path)
            continue
        total, total_old = total + new, total_old + old
        todo.append((new + old, path))
    while todo and time.monotonic() < end:
        batch, size = [], 0
        while todo and len(batch) < 200 and size < HIDDEN_LIMIT // 10:
            size += todo[0][0]
            batch.append(todo.pop(0)[1])
        try:
            diff = _diff(rng, "--text", "--no-renames", paths=batch)
            yield from added_lines(diff, end, seen)
        except OutOfTime as stop:
            # Git prints the files in its own order: what comes before this one is done.
            here = order.get(stop.path or "", 0)
            rest = sorted((p for p in batch if order[p] >= here), key=order.__getitem__)
            left = rest + [path for _size, path in todo] + left
            break
    else:
        left = [path for _size, path in todo] + left
    _warn(
        f"limits: {HIDDEN_LIMIT // 1_000_000} MB of new and {HIDDEN_OLD_LIMIT // 1_000_000} MB "
        f"of old content, {HIDDEN_SECONDS} seconds",
        left,
    )
    # Every other file with content must have been in a diff: never skip one in silence.
    known = seen.union(left)
    _warn(
        "git can't find the name on this system",
        [path for new, _old, path in files if new and path not in known],
    )


def _warn(why: str, paths: list[str]) -> None:
    if paths:
        names = ", ".join(map(readable, paths[:5]))
        more = f" and {len(paths) - 5} more" if len(paths) > 5 else ""
        sys.stderr.write(
            f"warning: not fully scanned for secrets ({why}): {names}{more}\n"
        )


def _hidden_files(rng: list[str]) -> list[tuple[int, int, str]]:
    """(new size, old size, path) of each changed file with new content but no visible lines, in
    git's order."""
    options = ["diff", "-z", "--no-renames", "--no-abbrev", "--no-ext-diff"]
    options += ["--no-textconv", "--diff-filter=ACMRT"]
    stats = git(*options, "--numstat", *rng).split("\0")
    hidden = {x.split("\t", 2)[2] for x in stats if x.startswith("-\t-\t")}
    if not hidden:
        return []
    raw = git(*options, "--raw", *rng).split("\0")
    changes = [  # "<modes> <old hash> <new hash> <status>", then the path
        (raw[i].split()[2:5], raw[i + 1])
        for i in range(0, len(raw) - 1, 2)
        if raw[i + 1] in hidden
    ]
    # One call for all: a call per file takes too long for a commit with many images.
    out = git(
        *("cat-file", "--batch-check=%(objectsize)"),
        data="".join(f"{old}\n{new}\n" for (old, new, _status), _path in changes),
    ).splitlines()
    # "<hash> missing" if git doesn't have the object, such as the old version of a new file
    sizes = [int(size) if size.isdigit() else 0 for size in out]
    return [
        (sizes[2 * i + 1], sizes[2 * i], path)
        for i, ((old, new, status), path) in enumerate(changes)
        # The same content: only the mode changed. But a link that became a file (T) counts.
        if old != new or status == "T"
    ]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--base", help="base ref, e.g. origin/main (compares base...HEAD)")
    src.add_argument("--staged", action="store_true", help="scan staged changes")
    src.add_argument("--all", action="store_true", help="scan every tracked file")
    p.add_argument("--head", default="HEAD")
    p.add_argument("--json", action="store_true", help="print findings as JSON")
    args = p.parse_args(argv)

    # The system's encoding may lack a character.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    # git's paths start there
    os.chdir(native(git("rev-parse", "--show-toplevel").rstrip("\r\n")))
    files, lines = collect(args)
    findings: list[Finding] = []
    allowed = allowed_env_files(args.head if args.base else "HEAD")
    for f in files:
        if is_forbidden(f) and f not in allowed:
            findings.append(
                Finding(
                    f,
                    1,
                    "Forbidden file committed",
                    "secret/env/key files must never be committed; remove it, add it to .gitignore, rotate any values it held"
                    f" (an env file kept on purpose, without secrets: see {ALLOW_LIST} in the hooks docs)",
                )
            )
    for path, lineno, text in lines:
        if path in allowed:  # its values usually have no quotes
            text = ENV_VALUE.sub(_quoted, text)
        findings.extend(scan_line(path, lineno, text))

    for finding in findings:
        finding.path, finding.detail = map(readable, (finding.path, finding.detail))
    if args.json:
        print(json.dumps([asdict(f) for f in findings], indent=2))
    else:
        for f in findings:
            print(f"{f.path}:{f.line}  [{f.severity}] {f.kind}: {f.detail}")
        print(f"\n{len(findings)} finding(s) in {len(files)} file(s).", file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
