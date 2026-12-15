#!/usr/bin/env python3
"""Validate every skill in skills/ against the Sandhata skill standard.

Standard library only, so it runs anywhere with Python 3.9+.

Usage: python3 scripts/validate_skills.py [skills_dir]
Exit code 0 = all good, 1 = errors found.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME_RE = re.compile(r"^sandhata-[a-z0-9]+(-[a-z0-9]+)*$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
STATUSES = {"draft", "approved", "deprecated"}
MAX_NAME = 64
MAX_DESCRIPTION = 1024
MAX_LINES_WARN = 500
ALLOWED_TOP_LEVEL = {
    "name",
    "description",
    "metadata",
    "license",
    "compatibility",
    "allowed-tools",
    # Claude Code extensions (applied when the skill is run by name; other tools ignore them)
    "model",
    "effort",
}
MODEL_TIERS = {"advanced", "standard", "light", "adaptive"}
ADOPTIONS = {"mandatory", "optional"}
EFFORTS = {"low", "medium", "high", "xhigh", "max"}
MODEL_ALIASES = {"opus", "fable", "sonnet", "haiku", "inherit"}
ADVANCED_MODELS = {"opus", "fable"}
ADVANCED_EFFORTS = {"high", "xhigh", "max"}


def parse_frontmatter(text: str) -> tuple[dict, str | None]:
    """Minimal YAML subset parser: top-level keys, one nested map, and >- / | blocks."""
    if not text.startswith("---\n"):
        return {}, "SKILL.md must start with '---' frontmatter"
    end = text.find("\n---", 4)
    if end == -1:
        return {}, "frontmatter is not closed with '---'"
    lines = text[4:end].splitlines()
    data: dict = {}
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if line.startswith(" "):
            return {}, f"unexpected indentation: {line!r}"
        key, _, value = line.partition(":")
        key, value = key.strip(), value.split(" #")[0].strip()
        if value in (">-", ">", "|", "|-"):
            block = []
            i += 1
            while i < len(lines) and (lines[i].startswith(" ") or not lines[i].strip()):
                block.append(lines[i].strip())
                i += 1
            joiner = " " if value.startswith(">") else "\n"
            data[key] = joiner.join(b for b in block if b).strip()
            continue
        if value == "":
            nested = {}
            i += 1
            while i < len(lines) and lines[i].startswith(" "):
                k, _, v = lines[i].strip().partition(":")
                nested[k.strip()] = v.split(" #")[0].strip().strip("\"'")
                i += 1
            data[key] = nested
            continue
        data[key] = value.strip("\"'")
        i += 1
    return data, None


def _one_of(value: object, allowed: set[str]) -> bool:
    """True if value is a string in allowed (empty YAML values parse to {} and must fail)."""
    return isinstance(value, str) and value in allowed


def validate_skill(skill_dir: Path) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return [f"{skill_dir.name}: missing SKILL.md"], warnings

    text = skill_md.read_text(encoding="utf-8")
    fm, err = parse_frontmatter(text)
    p = f"{skill_dir.name}/SKILL.md"
    if err:
        return [f"{p}: {err}"], warnings

    name = fm.get("name", "")
    if not name:
        errors.append(f"{p}: 'name' is required")
    else:
        if name != skill_dir.name:
            errors.append(f"{p}: name '{name}' must match folder '{skill_dir.name}'")
        if not NAME_RE.match(name):
            errors.append(
                f"{p}: name must match 'sandhata-<kebab-case>' (lowercase, digits, hyphens)"
            )
        if len(name) > MAX_NAME:
            errors.append(f"{p}: name longer than {MAX_NAME} chars")

    desc = fm.get("description", "")
    if not desc:
        errors.append(f"{p}: 'description' is required")
    elif len(desc) > MAX_DESCRIPTION:
        errors.append(f"{p}: description is {len(desc)} chars (max {MAX_DESCRIPTION})")
    elif "use when" not in desc.lower():
        warnings.append(
            f"{p}: description should say when to use the skill ('Use when ...')"
        )

    unknown = set(fm) - ALLOWED_TOP_LEVEL
    if unknown:
        errors.append(
            f"{p}: non-standard frontmatter keys {sorted(unknown)}; put extras under 'metadata'"
        )

    meta = fm.get("metadata")
    if not isinstance(meta, dict):
        errors.append(f"{p}: 'metadata' with owner, version, status is required")
    else:
        if not meta.get("owner"):
            errors.append(f"{p}: metadata.owner is required")
        if not SEMVER_RE.match(meta.get("version", "")):
            errors.append(f"{p}: metadata.version must be semver (e.g. 0.1.0)")
        if not _one_of(meta.get("status"), STATUSES):
            errors.append(f"{p}: metadata.status must be one of {sorted(STATUSES)}")
        if not _one_of(meta.get("adoption"), ADOPTIONS):
            errors.append(
                f"{p}: metadata.adoption must be one of {sorted(ADOPTIONS)} (docs/governance.md)"
            )
        tier = meta.get("model-tier")
        if not _one_of(tier, MODEL_TIERS):
            errors.append(
                f"{p}: metadata.model-tier must be one of {sorted(MODEL_TIERS)} (docs/model-policy.md)"
            )
        elif tier == "advanced":
            # AGENTS.md rule 3: advanced-tier skills pin the model and say what to do below it.
            m = fm.get("model")
            if not (
                _one_of(m, ADVANCED_MODELS)
                or (
                    isinstance(m, str) and m.startswith(("claude-opus", "claude-fable"))
                )
            ):
                errors.append(
                    f"{p}: advanced-tier skill must set 'model' (opus or fable)"
                )
            if not _one_of(fm.get("effort"), ADVANCED_EFFORTS):
                errors.append(
                    f"{p}: advanced-tier skill must set 'effort' to high, xhigh or max"
                )
            if not re.search(r"^## Model\b", text, re.MULTILINE):
                errors.append(
                    f"{p}: advanced-tier skill must have a '## Model' section"
                )

    effort = fm.get("effort")
    if "effort" in fm and not _one_of(effort, EFFORTS):
        errors.append(f"{p}: effort must be one of {sorted(EFFORTS)}")
    if "model" in fm:
        model = fm["model"]
        if not isinstance(model, str) or not (
            model in MODEL_ALIASES or model.startswith("claude-")
        ):
            errors.append(
                f"{p}: model must be one of {sorted(MODEL_ALIASES)} or a 'claude-...' model ID"
            )

    n_lines = text.count("\n") + 1
    if n_lines > MAX_LINES_WARN:
        warnings.append(
            f"{p}: {n_lines} lines; move detail into references/ (target < {MAX_LINES_WARN})"
        )

    for ref in re.findall(r"`((?:references|scripts|assets)/[^`\s]+)`", text):
        if "<" not in ref and not (skill_dir / ref).exists():
            errors.append(f"{p}: references missing file '{ref}'")

    return errors, warnings


def validate_manifests() -> list[str]:
    errors = []
    for rel in (".claude-plugin/plugin.json", ".claude-plugin/marketplace.json"):
        path = ROOT / rel
        if not path.exists():
            errors.append(f"{rel}: missing")
            continue
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{rel}: invalid JSON ({exc})")
    return errors


def list_adoption(skills_dir: Path, level: str) -> list[str]:
    """Names of skills whose frontmatter has metadata.adoption == level (for install.sh)."""
    names = []
    for d in sorted(d for d in skills_dir.iterdir() if d.is_dir()):
        md = d / "SKILL.md"
        if not md.is_file():
            continue
        fm, err = parse_frontmatter(md.read_text(encoding="utf-8"))
        meta = fm.get("metadata") if not err else None
        if isinstance(meta, dict) and meta.get("adoption") == level:
            names.append(d.name)
    return names


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--list-adoption":
        args = sys.argv[2:]
        usage = f"usage: validate_skills.py --list-adoption {{{'|'.join(sorted(ADOPTIONS))}}} [skills_dir]"
        if not 1 <= len(args) <= 2 or args[0] not in ADOPTIONS:
            print(usage, file=sys.stderr)
            return 2
        skills_dir = Path(args[1]) if len(args) == 2 else ROOT / "skills"
        if not skills_dir.is_dir():
            print(f"not a directory: {skills_dir}\n{usage}", file=sys.stderr)
            return 2
        print("\n".join(list_adoption(skills_dir, args[0])))
        return 0
    skills_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "skills"
    skill_dirs = sorted(d for d in skills_dir.iterdir() if d.is_dir())
    all_errors = validate_manifests()
    all_warnings: list[str] = []
    for d in skill_dirs:
        e, w = validate_skill(d)
        all_errors += e
        all_warnings += w

    for w in all_warnings:
        print(f"WARN  {w}")
    for e in all_errors:
        print(f"ERROR {e}")
    print(
        f"\nChecked {len(skill_dirs)} skill(s): {len(all_errors)} error(s), {len(all_warnings)} warning(s)."
    )
    return 1 if all_errors else 0


if __name__ == "__main__":
    sys.exit(main())
