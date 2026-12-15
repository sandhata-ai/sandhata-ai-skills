#!/usr/bin/env python3
"""Sandhata recommended agent hooks, one portable script for Claude Code, Codex, Cursor and Copilot.

Subcommands (each reads the tool's hook JSON on stdin):
  context  SessionStart: print short repo facts and the Sandhata standards for the agent.
  guard    PreToolUse: block destructive or policy-breaking shell commands and secret-file reads,
           and run the secret scan before `git commit` / `git push`.
  format   PostToolUse: format the files the agent just edited (ruff, prettier) if available.

  python3 sandhata_hooks.py <context|guard|format> --tool <claude|codex|cursor|copilot>

Blocking uses exit code 2 with the reason on stderr, which all four tools treat as "deny".
Cursor and Copilot also get their JSON decision on stdout. Hooks are guard rails, not a
security boundary: CI (secret scan, tests, coverage) still decides. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HYGIENE = HERE / "check_pr_hygiene.py"
TOOLS = ("claude", "codex", "cursor", "copilot")
PROTECTED = set(os.environ.get("SANDHATA_PROTECTED_BRANCHES", "main master").split())
SECRET_FILE = re.compile(
    r"(^|/)(\.env(\.[^/]*)?|[^/]*\.env|id_(rsa|dsa|ecdsa|ed25519)|[^/]*\.(pem|key|p12|pfx)"
    r"|\.npmrc|\.pypirc|credentials(\.json)?|[^/]*\.tfstate)$"
)
SECRET_FILE_OK = re.compile(r"\.(example|sample|template|dist)$|\.pub$")
SHELL_TOOLS = {"bash", "shell", "run_shell_command", "terminal", "powershell", "exec"}
READ_TOOLS = {"read", "view", "read_file", "readfile", "open_file", "cat", "grep"}
EDIT_TOOLS = {
    "edit",
    "write",
    "multiedit",
    "create",
    "str_replace",
    "str_replace_editor",
    "apply_patch",
    "write_file",
    "edit_file",
    "multi_edit",
    "insert",
    "notebookedit",
}
READERS = {
    "cat",
    "less",
    "more",
    "head",
    "tail",
    "bat",
    "strings",
    "xxd",
    "od",
    "nl",
    "tac",
    "grep",
    "egrep",
    "fgrep",
    "rg",
    "ag",
    "sed",
    "awk",
    "cut",
    "base64",
    "cp",
    "diff",
}
FORMAT_TIMEOUT = 30
SCAN_TIMEOUT = 40  # + git calls stays under the 90s hook timeout
GIT_TIMEOUT = 5


# ---------------------------------------------------------------- payload handling


def load_payload() -> dict:
    raw = sys.stdin.read()
    try:
        data = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _maybe_json(value: object) -> object:
    if isinstance(value, str) and value.strip().startswith(("{", "[")):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def tool_name(p: dict) -> str:
    return str(p.get("tool_name") or p.get("toolName") or "").lower()


def tool_args(p: dict) -> dict:
    """Tool arguments in any tool's shape (Claude/Codex tool_input, Copilot toolArgs)."""
    for key in ("tool_input", "toolArgs", "tool_args", "input"):
        val = _maybe_json(p.get(key))
        if isinstance(val, dict):
            return val
    return {}


def shell_command(p: dict) -> str | None:
    """The shell command an agent is about to run, or None if this isn't a shell call."""
    if p.get("hook_event_name") == "beforeShellExecution" or (
        "command" in p and "tool_name" not in p and "toolName" not in p
    ):
        cmd = p.get("command")  # Cursor beforeShellExecution
    else:
        name = tool_name(p)
        args = tool_args(p)
        if name and name not in SHELL_TOOLS:
            return None
        cmd = args.get("command", args.get("cmd"))
    if isinstance(cmd, list):  # Codex may send argv, e.g. ["bash", "-lc", "..."]
        cmd = cmd[-1] if len(cmd) >= 3 and cmd[1] in ("-c", "-lc") else shlex.join(cmd)
    return cmd if isinstance(cmd, str) and cmd.strip() else None


def file_paths(p: dict) -> list[str]:
    """Files a tool call reads or edits, from any tool's payload shape."""
    found: list[str] = []
    sources = [p, tool_args(p)]
    for src in sources:
        for key in ("file_path", "path", "filePath", "notebook_path", "target_file"):
            val = src.get(key)
            if isinstance(val, str) and val:
                found.append(val)
    # Codex apply_patch: "*** Update File: path" / "*** Add File: path"
    for src in sources:
        for val in src.values():
            if isinstance(val, str) and "*** " in val:
                found += re.findall(
                    r"^\*\*\* (?:Update|Add) File: (.+)$", val, re.MULTILINE
                )
    seen: set[str] = set()
    return [f for f in found if not (f in seen or seen.add(f))]


def repo_root(p: dict) -> Path:
    roots = p.get("workspace_roots")
    if isinstance(p.get("cwd"), str):
        start = Path(p["cwd"])
    elif isinstance(roots, list) and roots and isinstance(roots[0], str):
        start = Path(roots[0])
    else:
        start = Path.cwd()
    try:
        out = subprocess.run(
            ["git", "-C", str(start), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT,
        )
        if out.returncode == 0 and out.stdout.strip():
            return Path(out.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    return start


# ---------------------------------------------------------------- decisions


def allow(tool: str) -> int:
    if tool == "cursor":
        print(json.dumps({"permission": "allow"}))
    return 0


def deny(tool: str, reason: str) -> int:
    msg = f"Blocked by Sandhata hook: {reason}"
    if tool == "cursor":
        print(
            json.dumps(
                {"permission": "deny", "user_message": msg, "agent_message": msg}
            )
        )
    elif tool == "copilot":
        print(
            json.dumps({"permissionDecision": "deny", "permissionDecisionReason": msg})
        )
    print(msg, file=sys.stderr)
    return 2


# ---------------------------------------------------------------- guard rules


def _is_secret(path: str) -> bool:
    return (
        not path.startswith("-")
        and bool(SECRET_FILE.search(path))
        and not SECRET_FILE_OK.search(path)
    )


HEREDOC = re.compile(r"(?<!<)<<-?(?!<)\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")


def _strip_heredocs(cmd: str) -> str:
    """Drop heredoc bodies (e.g. commit messages): they are text, not commands."""
    out: list[str] = []
    end: str | None = None
    for line in cmd.split("\n"):
        if end is not None:
            if line.strip() == end:
                end = None
            continue
        out.append(line)
        m = HEREDOC.search(line)
        if m:
            end = m.group(2)
    return "\n".join(out)


def _segments(cmd: str) -> list[tuple[list[str], str, list[str]]]:
    """Split a shell line into simple commands, quote-aware.

    Returns (tokens, operator after it, files read on stdin via `<`) triples. Quoted text (commit messages, grep patterns)
    stays inside one token, so it is never mistaken for a command.
    """
    lex = shlex.shlex(_strip_heredocs(cmd), posix=True, punctuation_chars=";&|()<>\n")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        tokens = list(lex)
    except ValueError:  # unbalanced quotes: fall back to a plain split
        tokens = re.split(r"\s+", cmd)
    segs: list[tuple[list[str], str, list[str]]] = []
    cur: list[str] = []
    stdin: list[str] = []
    skip_next = ""  # "" = no redirection pending; "in" = input target; "out" = other
    for tok in tokens:
        if not tok:
            continue
        is_punct = set(tok) <= set(";&|()<>\n")
        if is_punct and ("<" in tok or ">" in tok) and "(" not in tok:
            # Redirection (>, 2>&1, <<EOF, &>): not an argument. Drop a preceding fd number
            # and the target word, so `> .env` is not read as a file argument. Keep input
            # targets (`< .env`), because the command reads them.
            if cur and cur[-1].isdigit():
                cur.pop()
            is_input = "<" in tok and not tok.startswith("<<") and ">" not in tok
            skip_next = "in" if is_input else "out"
            continue
        if skip_next and not is_punct:
            if skip_next == "in":
                stdin.append(tok)
            skip_next = ""
            continue
        skip_next = ""
        if is_punct:  # separators, including `(`, `<(` and `>(` subshell openers
            if cur or stdin:
                segs.append((cur, tok.strip("\n") or ";", stdin))
            cur, stdin = [], []
        else:
            cur.append(tok)
    if cur or stdin:
        segs.append((cur, "", stdin))
    cleaned = []
    for toks, op, ins in segs:
        # drop env assignments, `$` before a subshell, and common wrappers
        while toks and (
            re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", toks[0])
            or toks[0] in ("$", "sudo", "command", "env", "time", "nohup", "exec")
        ):
            toks = toks[1:]
        if toks or ins:
            cleaned.append((toks or [""], op, ins))
    return cleaned


# Options that take the next word as their value, per program.
VALUE_OPTS = {
    "grep": {
        "-A",
        "-B",
        "-C",
        "-m",
        "-e",
        "-f",
        "--max-count",
        "--context",
        "--after-context",
        "--before-context",
        "--regexp",
        "--file",
        "--include",
        "--exclude",
        "--exclude-dir",
    },
    "rg": {
        "-A",
        "-B",
        "-C",
        "-m",
        "-e",
        "-f",
        "-g",
        "-t",
        "-T",
        "--type",
        "--type-not",
        "--glob",
        "--iglob",
        "--max-count",
        "--context",
        "--after-context",
        "--before-context",
        "--regexp",
        "--file",
        "-j",
        "--threads",
        "-M",
    },
    "ag": {"-A", "-B", "-C", "-m", "-G", "--file-search-regex", "--ignore"},
    "sed": {"-e", "-f", "--expression", "--file", "-l"},
    "awk": {"-e", "-f", "-F", "-v"},
    "cut": {"-d", "-f", "-c", "-b"},
    "head": {"-n", "-c"},
    "tail": {"-n", "-c"},
    "git push": {"-o", "--push-option", "--repo", "--receive-pack", "--exec"},
}
VALUE_OPTS["egrep"] = VALUE_OPTS["fgrep"] = VALUE_OPTS["grep"]
PATTERN_OPTS = {"-e", "-f", "--regexp", "--file", "--expression"}


def _positional(args: list[str], value_opts: set[str]) -> list[str]:
    """Non-option arguments, skipping the values of options that take one."""
    out: list[str] = []
    skip = False
    for a in args:
        if skip:
            skip = False
        elif a == "--":
            continue
        elif a in value_opts:
            skip = True
        elif not a.startswith("-") or a == "-":
            out.append(a)
    return out


def _short_flags(toks: list[str]) -> set[str]:
    flags: set[str] = set()
    for t in toks:
        if re.match(r"^-[A-Za-z]+$", t):
            flags.update(t[1:])
    return flags


def _git_parts(args: list[str]) -> tuple[str, list[str], str | None]:
    """(subcommand, its args, -C dir) for `git <global options> <sub> ...`."""
    cdir = None
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") and i + 1 < len(
            args
        ):
            if a == "-C":
                cdir = args[i + 1]
            i += 2
        elif a.startswith("-"):
            i += 1
        else:
            return a, args[i + 1 :], cdir
    return "", [], cdir


BROAD_RM = re.compile(
    r"^(/|/\*|~|~/|~/\*|\$HOME/?\*?|\$\{HOME\}/?\*?|\.|\./|\./\*|\.\.|\.\./?\*?|\*|/[^/]+/?)$"
)
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
# Readers whose first non-option argument is a pattern or script, not a file.
PATTERN_FIRST = {"grep", "egrep", "fgrep", "rg", "ag", "sed", "awk"}


def _push_targets(rest: list[str], root: Path) -> tuple[set[str], bool]:
    """Branches a `git push` writes to, and whether it deletes them."""
    positional = _positional(rest, VALUE_OPTS["git push"])
    delete = "--delete" in rest or "d" in _short_flags(rest)
    refspecs = positional[1:]  # first positional is the remote
    current = _git(root, "rev-parse", "--abbrev-ref", "HEAD") or ""
    targets: set[str] = set()
    for spec in refspecs or ["HEAD"]:
        spec = spec.lstrip("+")
        dst = spec.split(":", 1)[1] if ":" in spec else spec
        if spec.startswith(":"):
            delete = True
        dst = re.sub(r"^refs/heads/", "", dst)
        targets.add(current if dst in ("HEAD", "") else dst)
    return targets, delete


def check_command(cmd: str, root: Path, depth: int = 0) -> str | None:
    """Return a reason to block the command, or None."""
    segs = _segments(cmd)
    for i, (toks, op, stdin) in enumerate(segs):
        for path in stdin:
            if _is_secret(path):
                return f"reading {path} would put secrets into the AI's context."
        prog = os.path.basename(toks[0])
        args = toks[1:]
        # bash -c "..." and friends: check the inner command too
        if prog in SHELLS and depth < 3:
            for flag in ("-c", "-lc", "-ic"):
                if flag in args and args.index(flag) + 1 < len(args):
                    inner = check_command(args[args.index(flag) + 1], root, depth + 1)
                    if inner:
                        return inner
        if prog in ("curl", "wget") and op == "|" and i + 1 < len(segs):
            nxt = os.path.basename(segs[i + 1][0][0])
            if nxt in SHELLS or nxt in ("python", "python3", "node", "perl", "ruby"):
                return "piping a download into an interpreter runs untrusted code. Download, read, then run it."
        if prog == "rm":
            flags = _short_flags(args) | {
                {"--recursive": "r", "--force": "f"}[a]
                for a in args
                if a in ("--recursive", "--force")
            }
            targets = [a for a in args if not a.startswith("-")]
            if flags & {"r", "R"}:
                broad = [t for t in targets if BROAD_RM.match(t)]
                if broad:
                    return f"recursive delete of a broad path ({broad[0]}). Delete specific paths instead."
        in_place = prog == "sed" and any(
            a == "--in-place" or re.match(r"^-[a-zA-Z]*i", a) for a in args
        )
        if (
            prog in READERS and not in_place
        ):  # `sed -i` edits; it does not read into context
            files = _positional(args, VALUE_OPTS.get(prog, set()))
            if prog in PATTERN_FIRST and not (PATTERN_OPTS & set(args)) and files:
                files = files[1:]
            if prog == "cp" and files:
                files = files[:-1]  # only the sources are read
            for path in files:
                if _is_secret(path):
                    return f"reading {path} would put secrets into the AI's context."
        if prog != "git":
            continue
        sub, rest, cdir = _git_parts(args)
        groot = (root / cdir) if cdir else root
        if "--no-verify" in rest or (sub == "commit" and "n" in _short_flags(rest)):
            return "--no-verify skips the repo's git hooks and secret checks."
        if sub == "reset" and "--hard" in rest:
            return (
                "git reset --hard discards work. Use git stash, or ask the user first."
            )
        if sub == "clean":
            sf = _short_flags(rest)
            if ("f" in sf or "--force" in rest) and sf & {"x", "X"}:
                return (
                    "git clean -x/-X deletes ignored files, including local .env files."
                )
        if sub == "push":
            force = (
                "--force" in rest
                or "f" in _short_flags(rest)
                or any(
                    r.startswith("+") for r in _positional(rest, VALUE_OPTS["git push"])
                )
            )
            lease = any(r.startswith("--force-with-lease") for r in rest)
            if force and not lease:
                return "force push rewrites shared history. Use --force-with-lease on your own branch."
            targets, delete = _push_targets(rest, groot)
            hit = sorted(targets & PROTECTED)
            if hit and (lease or force):
                return f"force push to a protected branch ({', '.join(hit)})."
            if hit and delete:
                return f"deleting a protected branch ({', '.join(hit)})."
        if sub == "add":
            if "-f" in rest or "--force" in rest:
                return "git add -f overrides .gitignore, which is how secret files get committed."
            for path in rest:
                if _is_secret(path):
                    return f"{path} looks like a secret file. Commit a .example template instead."
    return None


def _git(root: Path, *args: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def _warn(msg: str) -> None:
    print(f"Sandhata hook warning: {msg}", file=sys.stderr)


def _scan(root: Path, mode: list[str]) -> str | None:
    if not HYGIENE.is_file():
        _warn(f"secret scanner not found at {HYGIENE}; commit/push not scanned.")
        return None
    try:
        out = subprocess.run(
            [sys.executable, str(HYGIENE), *mode],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=SCAN_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        _warn(f"secret scan timed out after {SCAN_TIMEOUT}s; CI will still scan.")
        return None
    except OSError as exc:
        _warn(f"secret scan could not run ({exc.__class__.__name__}).")
        return None
    if out.returncode == 1:
        lines = [ln for ln in out.stdout.splitlines() if ln.strip()][:12]
        return (
            "the secret scan found problems (values masked):\n"
            + "\n".join(lines)
            + "\nRemove them, use environment variables or a secret store, then retry."
        )
    if out.returncode != 0:
        _warn(
            "secret scan failed (git error); commit/push not scanned. CI will still scan."
        )
    return None


def _push_base(root: Path) -> str | None:
    for ref in ("@{upstream}",):
        base = _git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", ref)
        if base:
            return base
    head = _git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if head:
        return head
    for cand in ("origin/main", "origin/master"):
        if _git(root, "rev-parse", "--verify", "--quiet", cand):
            return cand
    return None


def secret_scan(cmd: str, root: Path) -> str | None:
    """Before git commit / push, scan for secrets and forbidden files. Returns a reason to block."""
    for toks, _op, _in in _segments(cmd):
        if os.path.basename(toks[0]) != "git":
            continue
        sub, rest, cdir = _git_parts(toks[1:])
        groot = (root / cdir) if cdir else root
        if sub == "commit":
            reason = _scan(groot, ["--staged"])
        elif sub == "push":
            positional = _positional(rest, VALUE_OPTS["git push"])
            src = (
                positional[1].lstrip("+").split(":", 1)[0]
                if len(positional) > 1
                else ""
            )
            head = ["--head", src] if src and src != "HEAD" else []
            base = _push_base(groot)
            # No remote branch to compare with (first push of a new repo): scan every tracked file.
            reason = _scan(groot, ["--base", base, *head] if base else ["--all"])
        else:
            continue
        if reason:
            return reason
    return None


def guard(p: dict, tool: str) -> int:
    cmd = shell_command(p)
    if cmd:
        root = repo_root(p)
        reason = check_command(cmd, root) or secret_scan(cmd, root)
        return deny(tool, reason) if reason else allow(tool)
    is_read = (
        p.get("hook_event_name") == "beforeReadFile"
        or tool_name(p) in READ_TOOLS
        or tool_args(p).get("command") == "view"  # str_replace_editor view
    )
    if is_read:
        for path in file_paths(p):
            if _is_secret(path):
                return deny(
                    tool, f"reading {path} would put secrets into the AI's context."
                )
    return allow(tool)


# ---------------------------------------------------------------- format


def fmt(p: dict, tool: str) -> int:
    if os.environ.get("SANDHATA_HOOKS_FORMAT", "1") == "0":
        return 0
    # Only after edits: Copilot's postToolUse fires for every tool, including reads.
    if p.get("hook_event_name") != "afterFileEdit" and (
        tool_name(p) not in EDIT_TOOLS or tool_args(p).get("command") == "view"
    ):
        return 0
    root = repo_root(p)
    prettier = root / "node_modules" / ".bin" / "prettier"
    ruff = shutil.which("ruff")
    done = []
    for raw in file_paths(p):
        path = (root / raw).resolve() if not os.path.isabs(raw) else Path(raw).resolve()
        if not path.is_file() or root.resolve() not in path.parents:
            continue
        if any(part in (".git", "node_modules", ".venv") for part in path.parts):
            continue
        if path.suffix in (".py", ".pyi") and ruff:
            cmd = [ruff, "format", "--quiet", str(path)]
        elif (
            path.suffix
            in (
                ".js",
                ".jsx",
                ".ts",
                ".tsx",
                ".json",
                ".css",
                ".scss",
                ".md",
                ".yaml",
                ".yml",
            )
            and prettier.is_file()
        ):
            cmd = [str(prettier), "--write", "--log-level", "warn", str(path)]
        else:
            continue
        try:
            subprocess.run(cmd, cwd=root, capture_output=True, timeout=FORMAT_TIMEOUT)
            done.append(path.name)
        except (OSError, subprocess.SubprocessError):
            pass
    if done and tool in ("claude", "codex"):
        print(f"Formatted: {', '.join(done)}")
    return 0  # never fail the edit because of formatting


# ---------------------------------------------------------------- context


def context(p: dict, tool: str) -> int:
    root = repo_root(p)
    lines = [
        "Sandhata standards (from sandhata-ai-skills) apply in this repository:",
        "- Planning, design and every review use an advanced model; routine changes a standard one.",
        "- Code you write is reviewed by a separate reviewer subagent before any push "
        "(sandhata-review-before-push). Fix every BLOCKER and MAJOR first.",
        "- Unit coverage stays at 100%. No hard-coded secrets; never commit .env or key files.",
    ]
    if (root / "AGENTS.md").is_file():
        lines.append("- Repo rules are in AGENTS.md.")
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if branch:
        status = _git(root, "status", "--porcelain") or ""
        n = len([ln for ln in status.splitlines() if ln.strip()])
        lines.append(f"Git: on branch {branch}, {n} uncommitted file(s).")
        if branch in PROTECTED:
            lines.append(
                f"- {branch} is protected: create a branch before changing code."
            )
        log = _git(root, "log", "-3", "--format=%h %s")
        if log:
            lines.append("Recent commits:")
            lines += [f"  {ln[:120]}" for ln in log.splitlines()]
    notes = root / ".sandhata" / "session-notes.md"
    if notes.is_file():
        text = notes.read_text(encoding="utf-8", errors="replace").strip()[:2000]
        if text:
            lines += ["Notes from earlier sessions (.sandhata/session-notes.md):", text]
    text = "\n".join(lines)
    if tool == "cursor":
        print(json.dumps({"additional_context": text}))
    elif tool == "copilot":
        print(json.dumps({"additionalContext": text}))
    else:
        print(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=("context", "guard", "format"))
    ap.add_argument("--tool", choices=TOOLS, required=True)
    a = ap.parse_args(argv)
    payload = load_payload()
    return {"context": context, "guard": guard, "format": fmt}[a.command](
        payload, a.tool
    )


if __name__ == "__main__":
    sys.exit(main())
