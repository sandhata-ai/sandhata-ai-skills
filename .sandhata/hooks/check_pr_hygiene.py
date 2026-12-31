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
import fnmatch
import json
import math
import re
import subprocess
import sys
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


def git(*args: str) -> str:
    """Output of a git command, with its line breaks as they are."""
    try:
        out = subprocess.run(["git", *args], check=True, capture_output=True).stdout
    except subprocess.CalledProcessError as exc:
        error = exc.stderr.decode("utf-8", errors="replace").strip()
        sys.stderr.write(f"git {' '.join(args)} failed: {error}\n")
        sys.exit(2)
    return out.decode("utf-8", errors="replace")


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
        errors="replace",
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


def added_lines(diff: str) -> dict[str, list[tuple[int, str]]]:
    """{path: [(new_line_number, text), ...]} for every added line in a unified diff (-U0)."""
    out: dict[str, list[tuple[int, str]]] = {}
    path, lineno = None, 0
    for raw in diff.split("\n"):  # splitlines() also splits at a form feed and others
        if raw.startswith("+++ "):
            target = raw[4:].strip()
            if target.startswith('"'):  # git quotes a name with a special character
                target = re.sub(r"\\(.)", r"\1", target[1:-1])
            path = None if target == "/dev/null" else re.sub(r"^b/", "", target)
            if path is not None:
                out.setdefault(path, [])
        elif raw.startswith("@@"):
            m = re.search(r"\+(\d+)(?:,(\d+))?", raw)
            lineno = int(m.group(1)) if m else 0
        elif path is not None and raw.startswith("+") and not raw.startswith("+++"):
            out[path].append((lineno, raw[1:]))
            lineno += 1
    return out


def collect(
    args: argparse.Namespace,
) -> tuple[list[str], dict[str, list[tuple[int, str]]]]:
    if args.all:
        files = [f for f in git("ls-files", "-z").split("\0") if f]
        lines: dict[str, list[tuple[int, str]]] = {}
        for f in files:
            try:
                with open(f, encoding="utf-8", errors="ignore") as fh:
                    lines[f] = [(i, t.rstrip("\n")) for i, t in enumerate(fh, 1)]
            except (IsADirectoryError, FileNotFoundError):
                continue
        return files, lines
    rng = ["--cached"] if args.staged else [f"{args.base}...{args.head}"]
    files = [
        f
        for f in git("diff", "--name-only", "-z", "--diff-filter=ACMR", *rng).split(
            "\0"
        )
        if f
    ]
    return files, added_lines(
        git(
            *(
                "-c",
                "core.quotePath=false",
                "diff",
                "-U0",
                "--no-color",
                "--no-ext-diff",
            ),
            *("--src-prefix=a/", "--dst-prefix=b/", "--diff-filter=ACMR", *rng),
        )
    )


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

    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(
            errors="replace"
        )  # the system's encoding may lack a character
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
    for path, entries in lines.items():
        for lineno, text in entries:
            if path in allowed:  # its values usually have no quotes
                text = ENV_VALUE.sub(_quoted, text)
            findings.extend(scan_line(path, lineno, text))

    if args.json:
        print(json.dumps([asdict(f) for f in findings], indent=2))
    else:
        for f in findings:
            print(f"{f.path}:{f.line}  [{f.severity}] {f.kind}: {f.detail}")
        print(f"\n{len(findings)} finding(s) in {len(files)} file(s).", file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
