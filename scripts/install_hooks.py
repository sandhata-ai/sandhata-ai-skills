#!/usr/bin/env python3
"""Install the Sandhata recommended hooks into a repository (docs/hooks.md).

  python3 scripts/install_hooks.py --target <repo> --tool <claude|codex|cursor|copilot|all> [--dry-run]

Copies the hook script and the secret scanner to <repo>/.sandhata/hooks/, then adds the hooks to
each tool's config, keeping every hook that is already there:
  claude   .claude/settings.json      (merged)
  codex    .codex/hooks.json          (merged; trust them once with /hooks in Codex)
  cursor   .cursor/hooks.json         (merged)
  copilot  .github/hooks/sandhata.json (its own file; VS Code and the cloud agent read it too)
Re-running replaces earlier Sandhata entries, so it also upgrades. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK_SCRIPT = ROOT / "hooks" / "sandhata_hooks.py"
USAGE = ROOT / "hooks" / "sandhata_usage.py"
SCANNER = ROOT / "skills" / "sandhata-code-review" / "scripts" / "check_pr_hygiene.py"
CONFIGS = ROOT / "configs" / "hooks"
MARK = "sandhata_hooks.py"
NOTES_IGNORE = ".sandhata/session-notes.md"

# tool -> (template, destination, merge style)
TARGETS = {
    "claude": ("claude-settings.json", ".claude/settings.json", "nested"),
    "codex": ("codex-hooks.json", ".codex/hooks.json", "nested"),
    "cursor": ("cursor-hooks.json", ".cursor/hooks.json", "flat"),
    "copilot": ("copilot-sandhata.json", ".github/hooks/sandhata.json", "own"),
}


class InstallError(Exception):
    pass


def _ours(entry: object) -> bool:
    return MARK in json.dumps(entry)


def _without_ours(entries: list, style: str) -> list:
    """Remove earlier Sandhata hooks, keeping anything a user added (even in the same group)."""
    if style == "flat":
        return [e for e in entries if not _ours(e)]
    kept = []
    for group in entries:
        if isinstance(group, dict) and isinstance(group.get("hooks"), list):
            inner = [h for h in group["hooks"] if not _ours(h)]
            if inner:
                kept.append({**group, "hooks": inner})
            elif not group["hooks"]:
                kept.append(group)
        elif not _ours(group):
            kept.append(group)
    return kept


def merge(existing: dict, template: dict, style: str) -> dict:
    """Return existing config with Sandhata hooks added (earlier Sandhata entries replaced)."""
    if style == "own":
        return template
    out = dict(existing)
    hooks = out.get("hooks", {})
    if not isinstance(hooks, dict):
        raise InstallError("its 'hooks' value is not an object")
    hooks = dict(hooks)
    for event, entries in template["hooks"].items():
        current = hooks.get(event, [])
        if not isinstance(current, list):
            raise InstallError(f"hooks.{event} is not a list")
        hooks[event] = _without_ours(current, style) + entries
    out["hooks"] = hooks
    if style == "flat":
        out.setdefault("version", template.get("version", 1))
    return out


def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InstallError(
            f"not valid JSON ({exc.msg}, line {exc.lineno}); fix it or add the hooks by hand"
        ) from None
    if not isinstance(data, dict):
        raise InstallError("must contain a JSON object")
    return data


def install(target: Path, tools: list[str], dry_run: bool = False) -> list[str]:
    """Install hooks for tools into target. Returns a log of actions."""
    if not (target / ".git").exists():
        raise InstallError(f"{target} is not the root of a git repository")
    log: list[str] = []
    plans: list[tuple[Path, str]] = []
    for tool in tools:  # compute everything first so a bad config changes nothing
        template_name, dest, style = TARGETS[tool]
        template = json.loads((CONFIGS / template_name).read_text(encoding="utf-8"))
        path = target / dest
        try:
            merged = merge(_load(path), template, style)
        except InstallError as exc:
            raise InstallError(f"{path}: {exc}") from None
        plans.append((path, json.dumps(merged, indent=2) + "\n"))

    hook_dir = target / ".sandhata" / "hooks"
    for src in (HOOK_SCRIPT, USAGE, SCANNER):
        log.append(f"copy  {src.name} -> {hook_dir / src.name}")
        if not dry_run:
            hook_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, hook_dir / src.name)
    for path, text in plans:
        log.append(f"write {path}")
        if not dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    gitignore = target / ".gitignore"
    lines = (
        gitignore.read_text(encoding="utf-8").splitlines() if gitignore.exists() else []
    )
    if NOTES_IGNORE not in lines:
        log.append(f"add   {NOTES_IGNORE} to {gitignore}")
        if not dry_run:
            prefix = (
                ""
                if not lines or gitignore.read_text(encoding="utf-8").endswith("\n")
                else "\n"
            )
            with gitignore.open("a", encoding="utf-8") as fh:
                fh.write(f"{prefix}{NOTES_IGNORE}\n")
    if "codex" in tools:
        log.append(
            "note  Codex: run /hooks once and trust the Sandhata hooks before they run"
        )
    return log


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--target", required=True, type=Path, help="repository root")
    ap.add_argument("--tool", required=True, choices=[*TARGETS, "all"])
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    tools = list(TARGETS) if a.tool == "all" else [a.tool]
    try:
        for line in install(a.target.resolve(), tools, a.dry_run):
            print(("[dry-run] " if a.dry_run else "") + line)
    except InstallError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
