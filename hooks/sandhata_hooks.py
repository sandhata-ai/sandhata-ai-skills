#!/usr/bin/env python3
"""Sandhata recommended agent hooks, one portable script for Claude Code, Codex, Cursor and Copilot.

Subcommands (each reads the tool's hook JSON on stdin):
  context  SessionStart: print short repo facts and the Sandhata standards for the agent.
  guard    PreToolUse: block destructive or policy-breaking shell commands and secret-file reads,
           run the secret scan before `git commit` / `git push`, and block a push of code
           that no reviewer has approved.
  format   PostToolUse: format the files the agent just edited (ruff, prettier) if available.

  usage    Stop (Claude Code only): show the user what the turn used in tokens, and log it.

  python3 sandhata_hooks.py <context|guard|format|usage> --tool <claude|codex|cursor|copilot>

With `--user` (installed for one person, in Claude Code's personal settings), a subcommand other
than `guard` does nothing in a project that runs it itself, so nothing is shown or done twice.

Two more subcommands are run by an agent or a person, not by the tool:
  approve  Record that the current changes passed review, so that `guard` lets them be pushed.

  python3 sandhata_hooks.py approve [--committed | --rev REF ...] [file or directory ...]

  usage-report  Add up the logged token use, by model and by skill.

  python3 sandhata_hooks.py usage-report [--days 30]

Blocking uses exit code 2 with the reason on stderr, which all four tools treat as "deny".
Claude Code, Cursor and Copilot also get their JSON decision on stdout. For Claude Code the config
relies on that alone and always exits with 0: Copilot reads the same config and denies every call
when a hook fails, for example where there is no `python3`. Hooks are guard rails, not a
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
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

HERE = Path(__file__).resolve().parent
HYGIENE = HERE / "check_pr_hygiene.py"
MARK = Path(__file__).name
TOOLS = ("claude", "codex", "cursor", "copilot")
PROTECTED = set(os.environ.get("SANDHATA_PROTECTED_BRANCHES", "main master").split())
SECRET_FILE = re.compile(
    r"(^|/)(\.env(\.[^/]*)?|[^/]*\.env|id_(rsa|dsa|ecdsa|ed25519)|[^/]*\.(pem|key|p12|pfx)"
    r"|\.npmrc|\.pypirc|credentials(\.json)?|[^/]*\.tfstate)$"
)
SECRET_FILE_OK = re.compile(r"\.(example|sample|template|dist)$|\.pub$")
# Env files that a repository keeps on purpose (check_pr_hygiene.py has the same list).
ALLOW_LIST = ".sandhata/allowed-env-files"
MOVES = {"cd", "pushd", "popd", "chdir"}
ENV_FILE = re.compile(r"(^|/)(\.env(\.[^/]*)?|[^/]*\.env)$")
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
SNAPSHOT_TIMEOUT = 20
# Files a push may contain without a review: documentation, except Markdown that instructs agents.
DOC_SUFFIXES = {".md", ".rst", ".adoc", ".png", ".jpg", ".jpeg", ".gif", ".webp"}
DOC_NAMES = {"LICENSE", "NOTICE"}
AGENT_DOC = re.compile(
    r"(^|/)(AGENTS|CLAUDE|GEMINI|SKILL)(\.[^/]+)?\.md$|\.(agent|instructions)\.md$"
    r"|(^|/)copilot-instructions\.md$|prompt[^/]*\.md$"
    r"|(^|/)(agents|prompts?|skills|commands|rules|\.claude|\.cursor|\.codex)/",
    re.IGNORECASE,
)


# ---------------------------------------------------------------- payload handling


def load_payload() -> dict:
    # Tools send UTF-8, whatever the system's own encoding is (on Windows, often another one).
    raw = sys.stdin.buffer.read().decode("utf-8-sig", errors="replace")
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


def start_dir(p: dict) -> Path:
    """The directory the agent's command starts in."""
    roots = p.get("workspace_roots")
    if isinstance(p.get("cwd"), str):
        return Path(p["cwd"])
    if isinstance(roots, list) and roots and isinstance(roots[0], str):
        return Path(roots[0])
    return Path.cwd()


def top_level(start: Path) -> Path:
    top = _git(start, "rev-parse", "--show-toplevel")
    return Path(top) if top else start


def repo_root(p: dict) -> Path:
    return top_level(start_dir(p))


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
    elif tool in ("claude", "copilot"):
        decision = {"permissionDecision": "deny", "permissionDecisionReason": msg}
        if tool == "claude":
            decision = {
                "hookSpecificOutput": {"hookEventName": "PreToolUse", **decision}
            }
        print(json.dumps(decision))
    print(msg, file=sys.stderr)
    return 2


# ---------------------------------------------------------------- guard rules


def _is_secret(path: str, start: Path | None) -> bool:
    """Start is the directory that a relative path starts from. None: can't tell."""
    return (
        not path.startswith("-")
        and bool(SECRET_FILE.search(path))
        and not SECRET_FILE_OK.search(path)
        and not _allowed_env_file(path, start)
    )


def _default_branch(root: Path) -> str | None:
    """The remote's default branch, as last fetched."""
    head = _git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if head:
        return head
    for ref in ("origin/main", "origin/master"):
        if _git(root, "rev-parse", "--verify", "--quiet", ref):
            return ref
    return None


def _allowed_env_file(path: str, start: Path | None) -> bool:
    """Whether the default branch has this env file and lists it in ALLOW_LIST.

    Only that branch counts: there, a person has merged it, so an agent can't list a file for itself.
    Whatever isn't clear means no.
    """
    path = os.path.expanduser(path)
    if not ENV_FILE.search(path) or not (start or os.path.isabs(path)):
        return False
    try:
        full = ((start or Path()) / path).resolve()  # also behind a symlink
    except (OSError, RuntimeError, ValueError):
        return False
    prefix = _git(full.parent, "rev-parse", "--show-prefix")
    ref = _default_branch(full.parent)
    if prefix is None or ref is None:
        return False
    name = f"{prefix}{full.name}"
    lines = (_git(full.parent, "show", f"{ref}:{ALLOW_LIST}") or "").splitlines()
    return name in {line.split("#", 1)[0].strip() for line in lines} and (
        _git(full.parent, "cat-file", "-e", f"{ref}:{name}") is not None
    )


def _read_reason(path: str) -> str:
    hint = (
        f" If this repository keeps it on purpose, without secrets, a person can list it in "
        f"{ALLOW_LIST} on the default branch. For a listed file, use its path without `cd`."
        if ENV_FILE.search(path)
        else ""
    )
    return f"reading {path} would put secrets into the AI's context.{hint}"


HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")


def _skip_heredocs(text: str, i: int, ends: list[str]) -> int:
    """The position after the heredoc bodies that start at i. A body with no end is kept."""
    for end in ends:
        j = i
        while j < len(text):
            line, _, _ = text[j:].partition("\n")
            j += len(line) + 1
            if line.strip() == end:
                i = j
                break
    return min(i, len(text))


def _closing_backtick(text: str, i: int) -> int:
    while i < len(text) and text[i] != "`":
        i += 2 if text[i] == "\\" else 1
    return i


def _clean(text: str, i: int = 0, nested: bool = False) -> tuple[str, int, list[str]]:
    """Shell text without comments and heredoc bodies, which are text and not commands.

    Also returns the scripts inside `"$(…)"` and backticks, which are commands although they
    look like one quoted word. Nested means: stop at the `)` that closes a `$(`.
    """
    out: list[str] = []
    scripts: list[str] = []
    heredocs: list[str] = []
    quoted = False
    depth = 0
    while i < len(text):
        char = text[i]
        if char == "\\":
            out.append("" if text[i + 1 : i + 2] == "\n" else text[i : i + 2])
            i += 2
        elif char == "`" or (quoted and text.startswith("$(", i)):
            if char == "`":
                end = _closing_backtick(text, i + 1)
                script = text[i + 1 : end].replace("\\`", "`")
                i = end + 1
            else:
                script, i, inner = _clean(text, i + 2, nested=True)
                scripts += inner
            scripts.append(script)
            word = "$(" + re.sub(r"[\"'\\`]", "", script) + ")"
            out.append(word if quoted else f'"{word}"')
        elif char == '"':
            quoted = not quoted
            out.append(char)
            i += 1
        elif quoted:
            out.append(char)
            i += 1
        elif char == "'":
            end = text.find("'", i + 1)
            end = len(text) if end < 0 else end + 1
            out.append(text[i:end])
            i = end
        elif char == "#" and (not out or out[-1][-1:] in " \t\n;&|()"):
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
        elif text.startswith("<<<", i):
            out.append("<<<")
            i += 3
        elif char == "\n":
            out.append(char)
            i = _skip_heredocs(text, i + 1, heredocs)
            heredocs = []
        else:
            heredoc = HEREDOC.match(text, i)
            if heredoc:
                heredocs.append(heredoc.group(2))
            elif char == "(":
                depth += 1
            elif char == ")":
                if nested and not depth:
                    return "".join(out), i + 1, scripts
                depth -= 1
            piece = heredoc.group(0) if heredoc else char
            out.append(piece)
            i += len(piece)
    return "".join(out), i, scripts


# Programs that run another one, with their options that take a value.
WRAPPERS = {
    "builtin": (),
    "command": (),
    "coproc": (),
    "env": (
        *("-a", "-u", "-C", "-S", "-P"),
        *("--argv0", "--unset", "--chdir", "--split-string"),
    ),
    "exec": ("-a",),
    "gtimeout": ("-k", "-s", "--kill-after", "--signal"),
    "nice": ("-n", "--adjustment"),
    "nohup": (),
    "stdbuf": ("-i", "-o", "-e", "--input", "--output", "--error"),
    "sudo": (
        *("-u", "-g", "-h", "-p", "-C", "-D", "-R", "-T", "-U", "-r", "-t"),
        *("--user", "--group", "--host", "--prompt", "--close-from", "--chdir"),
        *("--chroot", "--command-timeout", "--other-user", "--role", "--type"),
    ),
    "time": ("-f", "-o", "--format", "--output"),
    "timeout": ("-k", "-s", "--kill-after", "--signal"),
}
# Their options that run it in another directory; `sudo -i` starts in the home folder.
MOVE_OPTIONS = {
    "env": {"-C", "--chdir"},
    "sudo": {"-D", "-R", "-i", "--chdir", "--chroot", "--login"},
}
# Programs for which a word `cd` is only a name.
STAYS = READERS | set(
    "[ echo ls make mkdir printf rm rmdir test touch type which".split()
)
KEYWORDS = ("$", "!", "{", "if", "then", "elif", "else", "while", "until", "do")


def _options(first: str, toks: list[str]) -> tuple[list[str], bool]:
    """What follows the options of a wrapper, and whether one of them changes the directory."""
    moved = False
    while toks and toks[0].startswith("-"):
        opt, toks = toks[0], toks[1:]
        if opt == "--":
            break
        name, has_value, value = opt.partition("=")
        # A long option may be shortened, for example --chd for --chdir.
        known = (*WRAPPERS[first], *MOVE_OPTIONS.get(first, ()))
        names = [k for k in known if len(name) > 2 and k.startswith(name)][:1] or [name]
        if not opt.startswith("--"):
            # a group such as -iu, the last one maybe with its value
            names, value = [f"-{c}" for c in opt[1:]], ""
            for i, short in enumerate(names):
                if short in WRAPPERS[first]:
                    names, value = names[: i + 1], opt[i + 2 :]
                    break
            has_value = value
        moved = moved or bool(MOVE_OPTIONS.get(first, set()) & set(names))
        if names and names[-1] in WRAPPERS[first] and not has_value and toks:
            value, toks = toks[0], toks[1:]
        if first == "env" and names and names[-1] in ("-S", "--split-string"):
            try:
                toks = shlex.split(value) + toks
            except ValueError:
                toks = value.split() + toks
    return toks, moved


def _unwrap(toks: list[str]) -> list[str]:
    """Drop env assignments, shell keywords and wrappers such as `sudo -u x` or `timeout 60`."""
    return _unwrapped(toks)[0]


def _unwrapped(toks: list[str]) -> tuple[list[str], bool]:
    """The command itself, and whether a wrapper runs it in another directory."""
    moved = False
    while toks:
        first = os.path.basename(toks[0])
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", toks[0]) or first in KEYWORDS:
            toks = toks[1:]
        elif first == "function":  # `function f { … }`: it runs later, who knows where
            toks, moved = toks[2:], True
        elif first in WRAPPERS:
            toks, moves = _options(first, toks[1:])
            moved = moved or moves or first == "coproc"  # it runs in a shell of its own
            if first.endswith("timeout"):
                toks = toks[1:]
        else:
            break
    return toks, moved


def _changes_dir(cmd: str, depth: int = 0) -> bool:
    """Whether any part of the command runs in another directory."""
    if depth > 3:
        return True
    for raw, _op, _in, _shell in _parse(cmd, unwrap=False):
        toks, moved = _unwrapped(raw)
        prog = os.path.basename(toks[0]) if toks else ""
        # Any word, for forms such as `builtin cd` or `coproc cd`. `grep cd` only reads.
        if moved or (prog not in STAYS and MOVES & set(toks)):
            return True
        if _changes_dir(_inner_script(prog, toks[1:]), depth + 1):
            return True
    return False


def _segments(cmd: str) -> list[tuple[list[str], str, list[str]]]:
    return [(toks, op, stdin) for toks, op, stdin, _shell in _parse(cmd)]


def _parse(
    cmd: str, unwrap: bool = True
) -> list[tuple[list[str], str, list[str], tuple[int, ...]]]:
    """Split a shell line into simple commands, quote-aware.

    Returns (tokens, operator after it, files read on stdin via `<`, subshell) for each. Quoted
    text (commit messages, grep patterns) stays inside one token, so it is never mistaken for a
    command. The subshell is the path of `( … )` groups the command is in: () for none.
    """
    cmd, _end, scripts = _clean(cmd)
    lex = shlex.shlex(cmd, posix=True, punctuation_chars=";&|()<>\n")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        tokens = list(lex)
    except ValueError:  # unbalanced quotes: fall back to a plain split
        tokens = re.findall(r"[;&|()<>\n]+|[^\s;&|()<>]+", cmd)
    segs: list[tuple[list[str], str, list[str], tuple[int, ...]]] = []
    shell: tuple[int, ...] = ()
    opened = 0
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
                segs.append((cur, tok.strip("\n") or ";", stdin, shell))
            cur, stdin = [], []
            for char in tok:
                if char == "(":
                    opened += 1
                    shell = (*shell, opened)
                elif char == ")":
                    shell = shell[:-1]
        else:
            cur.append(tok)
    if cur or stdin:
        segs.append((cur, "", stdin, shell))
    cleaned = []
    for toks, op, ins, where in segs:
        toks = _unwrap(toks) if unwrap else toks
        if toks or ins:
            cleaned.append((toks or [""], op, ins, where))
    for n, script in enumerate(scripts, 1):  # each runs in a subshell of its own
        cleaned += [
            (t, op, ins, (-n, *sub)) for t, op, ins, sub in _parse(script, unwrap)
        ]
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
                cdir = os.path.join(cdir or "", args[i + 1])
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


def _inner_script(prog: str, args: list[str]) -> str:
    """The script in `bash -c "…"` (also `-lc`, `-ec`, …), `eval …` or `trap "…" EXIT`."""
    if prog == "eval":
        return " ".join(args)
    if prog == "trap":
        args = args[1:] if args[:1] == ["--"] else args
        return args[0] if args else ""
    if prog in SHELLS:
        for i, arg in enumerate(args[:-1]):
            if re.match(r"^-[A-Za-z]*c$", arg):
                return args[i + 1]
    return ""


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


def check_command(
    cmd: str, root: Path, depth: int = 0, start: Path | None = None
) -> str | None:
    """Return a reason to block the command, or None."""
    # The checks don't follow a change of directory, so a relative path can be anywhere then.
    here = None if _changes_dir(cmd) else start
    segs = _segments(cmd)
    for i, (toks, op, stdin) in enumerate(segs):
        for path in stdin:
            if _is_secret(path, here):
                return _read_reason(path)
        prog = os.path.basename(toks[0])
        args = toks[1:]
        # bash -c "..." and friends: check the inner command too
        script = _inner_script(prog, args)
        if script and depth < 3:
            inner = check_command(script, root, depth + 1, here)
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
                if _is_secret(path, here):
                    return _read_reason(path)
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
                if _is_secret(path, here / cdir if here and cdir else here):
                    return f"{path} looks like a secret file. Commit a .example template instead."
    return None


def _git(root: Path, *args: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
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
            encoding="utf-8",
            errors="replace",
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
    for line in out.stderr.splitlines():
        if line.startswith("warning: not fully scanned"):
            _warn(line[len("warning: ") :])
    return None


def _push_base(root: Path) -> str | None:
    for ref in ("@{upstream}",):
        base = _git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", ref)
        if base:
            return base
    return _default_branch(root)


class _Place:
    """The directory a shell is in, the one before (`cd -`), and its `pushd` stack.

    None means: can't tell where."""

    def __init__(self, here: Path | None) -> None:
        self.here = here
        self.before: Path | None = None
        self.stack: list[Path | None] = []

    def copy(self) -> _Place:
        new = _Place(self.here)
        new.before, new.stack = self.before, list(self.stack)
        return new

    def move(self, to: Path | None) -> None:
        self.before, self.here = self.here, to

    def lose(self) -> None:
        self.move(None)
        self.stack = []

    def change(self, prog: str, args: list[str]) -> None:
        """Apply `cd`, `pushd` or `popd`."""
        if (
            prog == "popd"
        ):  # without a pushd before it, it fails or uses an unknown stack
            self.move(self.stack.pop() if self.stack and not args else None)
        elif prog == "pushd" and (len(args) != 1 or args[0][0:1] in ("-", "+")):
            self.lose()  # it swaps or turns the stack, or stays here with -n
        else:
            to = self._target(os.path.expanduser(args[-1] if args else "~"))
            if prog == "pushd":
                self.stack.append(self.here)
            self.move(to)

    def _target(self, target: str) -> Path | None:
        if target == "-":
            return self.before
        if "git rev-parse --show-toplevel" in target:
            return top_level(self.here) if self.here else None
        if self.here is None and not os.path.isabs(target):
            return None
        path = (self.here or Path()) / target
        return path if path.is_dir() else None


def _commands(
    cmd: str, start: Path | None, depth: int = 0
) -> Iterator[tuple[str, list[str], Path | None]]:
    """(program, arguments, directory) of each simple command, following `cd` and `bash -c`."""
    places = {(): _Place(start)}
    for raw, _op, _in, shell in _parse(cmd, unwrap=False):
        for i in range(1, len(shell) + 1):  # a subshell starts where its parent is
            places.setdefault(shell[:i], places[shell[: i - 1]].copy())
        place = places[shell]
        toks, moved = _unwrapped(raw)
        prog, args = os.path.basename(toks[0]) if toks else "", toks[1:]
        if prog in MOVES and not moved:
            place.change(prog, args)
        elif prog in MOVES or (prog not in STAYS | {"git"} and MOVES & set(args)):
            place.lose()  # a `cd` that this doesn't follow
        here = None if moved else place.here
        script = _inner_script(prog, args)
        if script and depth < 3:
            yield from _commands(script, here, depth + 1)
            if prog in ("eval", "trap") and _changes_dir(script):
                place.lose()  # these run in this shell, so what follows moves too
        yield prog, args, here


def _git_calls(cmd: str, start: Path) -> Iterator[tuple[str, list[str], Path | None]]:
    """(subcommand, its arguments, repository root) of each git call. Root None: can't tell."""
    redirected = re.search(r"\bGIT_(DIR|WORK_TREE)=|--(git-dir|work-tree)\b", cmd)
    for prog, args, cwd in _commands(cmd, start):
        if prog == "git":
            sub, rest, cdir = _git_parts(args)
            where = cwd
            if cdir and (cwd or os.path.isabs(cdir)):
                where = (cwd or Path()) / os.path.expanduser(cdir)
            known = where is not None and where.is_dir() and not redirected
            yield sub, rest, top_level(where) if known else None


def secret_scan(cmd: str, start: Path) -> str | None:
    """Before git commit / push, scan for secrets and forbidden files. Returns a reason to block."""
    for sub, rest, found in _git_calls(cmd, start):
        root = found or top_level(start)
        if sub == "commit":
            reason = _scan(root, ["--staged"])
        elif sub == "push":
            positional = _positional(rest, VALUE_OPTS["git push"])
            src = (
                positional[1].lstrip("+").split(":", 1)[0]
                if len(positional) > 1
                else ""
            )
            head = ["--head", src] if src and _resolves(root, src) else []
            base = _push_base(root)
            # No remote branch to compare with (first push of a new repo): scan every tracked file.
            reason = _scan(root, ["--base", base, *head] if base else ["--all"])
        else:
            continue
        if reason:
            return reason
    return None


# ---------------------------------------------------------------- review gate
#
# A push may contain only code that a reviewer has approved. An approval is a list of
# (path, mode, content hash), so it survives commits and amends, and stops applying to a file as
# soon as that file changes. Approvals live in the git directory: never committed, and shared by
# all worktrees. What the gate can't identify, it refuses, and says how to write it instead.

# Subcommands that change what a later push in the same command would send.
MOVES_REFS = set(
    "am checkout cherry-pick commit fetch merge pull rebase reset revert switch tag".split()
)


class GitError(Exception):
    pass


def review_gate_on() -> bool:
    return os.environ.get("SANDHATA_REVIEW_GATE", "on").lower() not in ("off", "0")


def _needs_review(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    is_doc = name in DOC_NAMES or Path(name).suffix.lower() in DOC_SUFFIXES
    return not is_doc or bool(AGENT_DOC.search(path))


def _git_list(root: Path, *args: str, env: dict[str, str] | None = None) -> list[str]:
    """NUL-separated output of a git command."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            timeout=SNAPSHOT_TIMEOUT,
            env={**os.environ, **(env or {})},
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise GitError(f"git {args[0]}: {exc.__class__.__name__}") from None
    if out.returncode != 0:
        raise GitError(os.fsdecode(out.stderr).strip() or f"git {args[0]} failed")
    return [os.fsdecode(x) for x in out.stdout.split(b"\0") if x]


def _states(
    root: Path, tree: str, paths: set[str], env: dict[str, str] | None = None
) -> dict[str, str]:
    """ "mode hash" of each path in a tree; "deleted" for a path that isn't there."""
    found = {}
    for entry in _git_list(root, "ls-tree", "-r", "-z", tree, env=env):
        meta, path = entry.split("\t", 1)
        mode, _kind, sha = meta.split()[:3]
        found[path] = f"{mode} {sha}"
    return {p: found.get(p, "deleted") for p in paths}


def _outgoing_paths(root: Path, *revs: str) -> set[str]:
    """Files touched by commits that are on no remote yet. For a merge, only files that differ
    from every parent: a resolved conflict, or changes from both sides in one file."""
    options = "--cc --name-only --no-renames --ignore-submodules=none --format= -z"
    return set(
        _git_list(
            root,
            *("-c", "log.showRoot=true", "log", *options.split()),
            *revs,
            *("--not", "--remotes", "--"),
        )
    )


def _committed(root: Path, *revs: str) -> set[tuple[str, str]]:
    """(path, state) of every file that pushing these revisions would send."""
    if not _outgoing_paths(root, *revs):
        return set()  # one call for the usual case of many old tags
    return {
        item
        for rev in revs
        for item in _states(root, rev, _outgoing_paths(root, rev)).items()
    }


def _working_tree(root: Path) -> set[tuple[str, str]]:
    """Like _committed for HEAD, plus everything not committed yet (untracked files too)."""
    has_head = _resolves(root, "HEAD")
    paths = _outgoing_paths(root, "HEAD") if has_head else set()
    index = root / (_git(root, "rev-parse", "--git-path", "index") or "")
    objects = (
        root / (_git(root, "rev-parse", "--git-path", "objects") or "")
    ).resolve()
    quoted = objects.as_posix().replace("\\", "\\\\").replace('"', '\\"')
    with tempfile.TemporaryDirectory() as tmp:
        # A copy of the index and a throwaway object store: the repository isn't touched.
        if index.is_file():
            shutil.copy2(index, Path(tmp) / "index")
        (Path(tmp) / "objects").mkdir()
        env = {
            "GIT_INDEX_FILE": str(Path(tmp) / "index"),
            "GIT_OBJECT_DIRECTORY": str(Path(tmp) / "objects"),
            "GIT_ALTERNATE_OBJECT_DIRECTORIES": f'"{quoted}"',
        }
        _git_list(root, "add", "-A", env=env)
        tree = _git_list(root, "write-tree", env=env)[0].strip()
        if has_head:
            diff = "diff-tree -r --name-only --no-renames -z HEAD".split()
        else:
            diff = "ls-tree -r --name-only -z".split()
        changed = _git_list(root, *diff, tree, env=env)
        return set(_states(root, tree, paths | set(changed), env).items())


def _local_dir(root: Path) -> Path:
    """Our folder inside .git: never committed, and shared by all worktrees."""
    common = _git(root, "rev-parse", "--git-common-dir")
    if not common:
        raise GitError("not a git repository")
    return (root / common).resolve() / "sandhata"


def _approvals_file(root: Path) -> Path:
    return _local_dir(root) / "approvals.jsonl"


def _approved(root: Path) -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    try:
        text = _approvals_file(root).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return found
    for line in text.splitlines():
        try:
            found.update((p, s) for p, s in json.loads(line)["files"])
        except (ValueError, KeyError, TypeError):
            continue  # a damaged line approves nothing
    return found


def _resolves(root: Path, rev: str) -> bool:
    commit = f"{rev}^{{commit}}"
    return bool(_git(root, "rev-parse", "--verify", "--quiet", commit))


def _push_sources(rest: list[str], root: Path) -> list[str]:
    """The local revisions a `git push` sends, as written."""
    if {"--dry-run", "--delete"} & set(rest) or _short_flags(rest) & {"n", "d"}:
        return []
    specs = _positional(rest, VALUE_OPTS["git push"])[1:]
    if specs[:1] == ["tag"] and len(specs) > 1:  # `git push origin tag v1`
        specs = specs[1:]
    sources = [
        spec.lstrip("+").split(":", 1)[0]
        for spec in specs
        if not (spec.startswith(":") and spec != ":")  # a deletion
    ]
    patterns = []
    if {"--all", "--branches", "--mirror"} & set(rest) or "" in sources:
        patterns.append("refs/heads")
    if {"--tags", "--mirror"} & set(rest):
        patterns.append("refs/tags")
    if any("*" in src for src in sources):
        patterns += ["refs/heads", "refs/tags"]
    refs = (
        _git(root, "for-each-ref", "--format=%(refname)", *patterns) if patterns else ""
    )
    if not specs and not patterns:
        sources = ["HEAD"]
    return [s for s in sources if s and "*" not in s] + (refs or "").splitlines()


def _approve_command(root: Path, sources: list[str]) -> str:
    script = Path(__file__).resolve()
    try:
        script = script.relative_to(root.resolve())
    except ValueError:
        pass
    head = _git(root, "rev-parse", "HEAD")
    if all(_git(root, "rev-parse", f"{src}^{{commit}}") == head for src in sources):
        what = "--committed"
    else:
        what = " ".join(f"--rev {shlex.quote(src)}" for src in sources)
    return f"python3 {shlex.quote(script.as_posix())} approve {what}"


def review_gate(cmd: str, start: Path) -> str | None:
    """Before git push, check that a reviewer approved every code file it contains."""
    if not review_gate_on():
        return None
    moved = False
    for sub, rest, root in _git_calls(cmd, start):
        renames = sub == "branch" and _short_flags(rest) & set("mMcCf")
        moved = moved or sub in MOVES_REFS or bool(renames)
        if sub != "push":
            continue
        if moved:
            return (
                "run `git push` as a separate command, after the commit, checkout or merge has "
                "finished, so that this hook can check exactly what is pushed."
            )
        if root is None:
            return (
                "can't tell which repository this pushes. Use `git -C <path> push` with the "
                "path written out, without variables, --git-dir, `env -C` or `sudo -D`, "
                "as a command of its own."
            )
        try:
            reason = _check_push(rest, root)
        except GitError as exc:
            _warn(f"the review was not checked, because git failed: {exc}")
            continue
        if reason:
            return reason
    return None


def _check_push(rest: list[str], root: Path) -> str | None:
    if not _git(root, "rev-parse", "--git-dir"):
        return None  # not a repository: git itself refuses
    sources = _push_sources(rest, root)
    for src in sources:
        if not _resolves(root, src):
            return (
                f"can't tell what `{src}` pushes. Name an existing branch or tag literally, "
                "or use `git push -u origin HEAD` for the current branch."
            )
    approved = _approved(root)

    def missing(*revs: str) -> set[str]:
        return {p for p, _ in _committed(root, *revs) - approved if _needs_review(p)}

    files = sorted(missing(*sources)) if sources else []
    if not files:
        return None
    unapproved = [src for src in sources if missing(src)]
    names = ", ".join(files[:8])
    more = f" and {len(files) - 8} more" if len(files) > 8 else ""
    return (
        f"no reviewer has approved this code: {names}{more}. Follow "
        "sandhata-review-before-push: run the self-checks, then have a separate reviewer "
        "agent (sandhata-reviewer, if installed) review the change, and fix every BLOCKER "
        "and MAJOR. When none are left, the reviewer, not you, runs "
        f"`{_approve_command(root, unapproved)}`. Then push again. If the user wants to push "
        "without a review, they can run the push in their own terminal."
    )


def self_approval(cmd: str, p: dict, tool: str) -> str | None:
    """Claude Code says which agent runs a command, so an author can't approve its own work."""
    if tool != "claude":
        return None
    for prog, args, _cwd in _commands(cmd, start_dir(p)):
        words = [prog, *args]
        script = next((i for i, w in enumerate(words) if w.endswith(MARK)), None)
        if script is not None and prog not in READERS and "approve" in words[script:]:
            break
    else:
        return None
    agent = str(p.get("agent_type") or "")
    if "review" in agent or (p.get("agent_id") and "implementer" not in agent):
        return None
    return (
        "the agent that wrote the code can't approve it. Start a separate reviewer agent "
        "(sandhata-reviewer, if installed); it records the approval itself when it finds no "
        "BLOCKER or MAJOR."
    )


def _chosen(
    states: set[tuple[str, str]], only: list[str], root: Path
) -> set[tuple[str, str]]:
    """The states of the named files and directories."""
    found: set[tuple[str, str]] = set()
    for arg in only:
        full = Path(os.path.abspath(arg))
        full = full.parent.resolve() / full.name  # keep a symlink itself as named
        hits = {
            (p, state)
            for p, state in states
            if full == root / p or full in (root / p).parents
        }
        if not hits:
            raise GitError(f"{arg} isn't part of the change")
        found |= hits
    return found


def approve(revs: list[str], only: list[str]) -> int:
    root = top_level(Path.cwd()).resolve()
    try:
        path = _approvals_file(root)
        states = _committed(root, *revs) if revs else _working_tree(root)
        if only:
            states = _chosen(states, only, root)
        if not states:
            print("Nothing to approve: no change that isn't on a remote already.")
            return 0
        record = {"time": int(time.time()), "files": sorted(states)}
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
        differs: set[str] = set()
        if not revs and _resolves(root, "HEAD"):
            names = {p for p, _ in states}
            differs = {p for p, _ in _committed(root, "HEAD") - states if p in names}
    except (GitError, OSError) as exc:
        print(f"error: {exc}\nNothing was approved.", file=sys.stderr)
        if not revs:
            print("To approve committed files only, add --committed.", file=sys.stderr)
        return 1
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    print(f"Approved for push, as they are now ({len(states)} file(s)):")
    for name, state in sorted(states):
        note = " (deleted)" if state == "deleted" else ""
        if name in differs:
            note += " (working copy only: the last commit has another version)"
        print(f"  {name}{note}")
    if differs:
        print("To approve what is committed instead, add --committed.")
    return 0


def guard(p: dict, tool: str) -> int:
    cmd = shell_command(p)
    if cmd:
        start = start_dir(p)
        reason = (
            check_command(cmd, top_level(start), start=start)
            or self_approval(cmd, p, tool)
            or secret_scan(cmd, start)
            or review_gate(cmd, start)
        )
        return deny(tool, reason) if reason else allow(tool)
    is_read = (
        p.get("hook_event_name") == "beforeReadFile"
        or tool_name(p) in READ_TOOLS
        or tool_args(p).get("command") == "view"  # str_replace_editor view
    )
    if is_read:
        for path in file_paths(p):
            if _is_secret(path, start_dir(p)):
                return deny(tool, _read_reason(path))
    return allow(tool)


# ---------------------------------------------------------------- format


def _uses_ruff(folder: Path, root: Path) -> bool:
    """Whether the project configures ruff for this folder, up to its root."""
    for d in (folder, *folder.parents):
        if (d / "ruff.toml").is_file() or (d / ".ruff.toml").is_file():
            return True
        try:
            text = (d / "pyproject.toml").read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        if re.search(r"^\[tool\.ruff\b", text, re.MULTILINE):
            return True
        if d == root:
            break
    return False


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
            if p.get("personal") and not _uses_ruff(path.parent, root.resolve()):
                continue  # not our standard to impose on every project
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


# The core of sandhata-concise. It is read again with every call, so keep it short.
LEAN = """\
- Tokens (sandhata-concise): every call sends the whole conversation again, so keep it small.
  - Search first, then read only the part you need. Read a short file once as a whole.
  - Write long output to a temporary file; show the exit code, the failures and the summary.
  - Combine independent commands in one call. Don't poll or fetch the same thing twice.
  - Use a subagent only for wide or independent work, and ask it for conclusions.
  - In chat, answer first and keep it short. Write commits, PRs, reviews, docs and warnings in full.
  - Never skip tests, checks or a review, or guess, to save tokens."""


def context(p: dict, tool: str) -> int:
    root = repo_root(p)
    lines = [
        "Sandhata standards (from sandhata-ai-skills) apply in this repository:",
        "- Planning, design and every review use an advanced model; only a review may fall "
        "back, and only when none is available. Routine changes use a standard one.",
        "- Code you write is reviewed by a separate reviewer subagent before any push "
        "(sandhata-review-before-push). Fix every BLOCKER and MAJOR first.",
        "- Unit coverage stays at 100%. No hard-coded secrets; never commit .env or key files.",
        LEAN,
    ]
    if review_gate_on():
        lines.append(
            "- `git push` is blocked until that reviewer has approved the exact code you push."
        )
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


# ---------------------------------------------------------------- token use


def _usage_module() -> ModuleType:
    sys.dont_write_bytecode = True  # no __pycache__ in the user's repository
    sys.path.insert(0, str(HERE))  # `python3 -I` leaves it out
    import sandhata_usage

    return sandhata_usage


def usage(p: dict, tool: str) -> int:
    """Never holds up the turn: whatever goes wrong, the user only misses a line."""
    if tool != "claude" or os.environ.get("SANDHATA_USAGE", "").lower() == "off":
        return 0
    try:
        sandhata_usage = _usage_module()
        project = os.environ.get("CLAUDE_PROJECT_DIR")
        root = Path(project) if project else start_dir(p)
        text = sandhata_usage.record(p, _usage_dir(root))
    except Exception as exc:  # the transcript's format can change with any release
        _warn(f"no token count for this turn ({type(exc).__name__}: {exc})")
        return 0
    if text:
        print(json.dumps({"systemMessage": text}))  # for the user, not for the model
    return 0


def _usage_dir(root: Path) -> Path:
    """In the repository's .git, or in the home folder for work outside a repository."""
    try:
        return _local_dir(root)
    except GitError:
        return Path.home() / ".sandhata" / "local"


def usage_report(days: int) -> int:
    sandhata_usage = _usage_module()
    print(sandhata_usage.report(_usage_dir(Path.cwd()), days))
    return 0


# ---------------------------------------------------------------- personal hooks


def _is_copilot(p: dict) -> bool:
    """Copilot also runs the hooks in Claude Code's settings. It sends a time, Claude Code doesn't."""
    return "timestamp" in p and "CLAUDECODE" not in os.environ


def _project_runs(command: str, p: dict) -> bool:
    """Whether the project's own Claude Code settings run this subcommand with its own script."""
    project = os.environ.get("CLAUDE_PROJECT_DIR")
    root = Path(project) if project else repo_root(p)
    script = root / ".sandhata" / "hooks" / MARK
    if not script.is_file() or script.samefile(__file__):
        return False  # in the home folder, the "project's" script is this one
    ours = re.compile(rf"{re.escape(MARK)}.* {command} --tool\b")
    for name in ("settings.json", "settings.local.json"):
        try:
            data = json.loads((root / ".claude" / name).read_text(encoding="utf-8"))
            groups = [g for event in data["hooks"].values() for g in event]
            commands = [str(h.get("command")) for g in groups for h in g["hooks"]]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if any(ours.search(c) and "--user" not in c for c in commands):
            return True
    return False


def run_hook(command: str, tool: str, personal: bool) -> int:
    payload = load_payload()
    if tool == "claude" and _is_copilot(payload):
        return 0  # Copilot has its own config, .github/hooks/sandhata.json
    if personal:
        # The guard always runs: the project's may be older, or not loaded in this session.
        if command != "guard" and _project_runs(command, payload):
            return 0
        payload["personal"] = True
    handlers = {"context": context, "guard": guard, "format": fmt, "usage": usage}
    return handlers[command](payload, tool)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "command",
        choices=("context", "guard", "format", "usage", "approve", "usage-report"),
    )
    ap.add_argument("--tool", choices=TOOLS)
    ap.add_argument(
        "--user",
        action="store_true",
        help="run as a personal hook: do nothing where the project has this hook itself",
    )
    ap.add_argument(
        "--committed",
        action="append_const",
        dest="rev",
        const="HEAD",
        help="approve: only what is committed, not the working tree",
    )
    ap.add_argument(
        "--rev", action="append", help="approve: another branch or tag, as committed"
    )
    ap.add_argument("--days", type=int, default=30, help="usage-report: how far back")
    ap.add_argument("files", nargs="*", help="approve: only these files or directories")
    a = ap.parse_intermixed_args(argv)
    if a.command == "approve":
        return approve(a.rev or [], a.files)
    if a.command == "usage-report":
        return usage_report(a.days)
    if not a.tool:
        ap.error("--tool is required")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        return run_hook(a.command, a.tool, a.user)
    except Exception as exc:
        if (a.command, a.tool) != ("guard", "claude"):
            raise
        # The config ends in `exit 0`, so without this nobody would see that the guard is broken.
        text = f"{type(exc).__name__}: {exc}"
        print(
            json.dumps({"systemMessage": f"Sandhata guard didn't check this: {text}"})
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
