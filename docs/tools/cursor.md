# Using Sandhata skills with Cursor

Cursor's agent discovers skills in these locations:

| Scope | Location |
|---|---|
| Project | `.cursor/skills/`. Nested directories scope a skill to files under them. |
| User | `~/.cursor/skills/` |
| Compatible locations (also read) | `.claude/skills/`, `.codex/skills/`, `~/.claude/skills/`, `~/.codex/skills/` |

That compatibility means a repo already set up with `--tool all` (which writes `.claude/skills`) works in Cursor with nothing extra.

## Install

```bash
scripts/install.sh --tool cursor --scope user                        # ~/.cursor/skills (symlinks)
scripts/install.sh --tool cursor --scope project --target <repo>     # <repo>/.cursor/skills (copies)
```

Restart Cursor or reload the window after installing.

## Use it

- The agent picks a skill automatically when your request matches its description.
- To call one explicitly, type `/` in agent chat and choose the skill.
- Check **Cursor Settings → Rules, Skills** to confirm the skills are listed. If one shows up under Rules instead, its frontmatter is invalid, so run `scripts/validate_skills.py`.

## Rules and skills

Cursor Rules (`.cursor/rules/*.mdc`) are for always-on or file-scoped project conventions. Use skills for task know-how that should load only when needed. Don't copy skill content into rules.
