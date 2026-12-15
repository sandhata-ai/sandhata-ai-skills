# Instructions for AI agents working in this repository

Codex, Cursor and GitHub Copilot read this file. Claude reads it through `CLAUDE.md`.

This repo is Sandhata's organisation-wide library of Agent Skills. When you add or change content here:

1. **One skill per folder** under `skills/`. The folder name must equal the `name` in its `SKILL.md` frontmatter.
2. **Names** are `sandhata-<kebab-case>`, 64 characters at most, using only lowercase letters, digits and hyphens.
3. **Frontmatter** must have `name`, `description` (1024 characters at most, saying *what* the skill does and *when* to use it) and `metadata.owner`, `metadata.version`, `metadata.status`, `metadata.adoption` (`mandatory` for planning, generic coding and review skills, approved by the AI Practice; `optional` for language- or stack-specific skills) and `metadata.model-tier` (`advanced`, `standard`, `light` or `adaptive`, as in `docs/model-policy.md`). Advanced-tier skills also set `model: opus` and `effort: high` for Claude Code, plus a `## Model` section that says what to do on a lower-tier model.
4. **Keep `SKILL.md` under about 500 lines.** Move long reference material into `references/` and link to it from `SKILL.md`.
5. **Stay portable.** Use only the standard Agent Skills fields, plus the Claude Code `model` and `effort` fields, which other tools ignore. Don't rely on one vendor's tool names in the instructions. Describe the action instead, for example "search the codebase" rather than a specific tool call.
6. **Never add** client names, client data, credentials, internal hostnames or anything confidential.
7. After any change, run `python3 scripts/validate_skills.py` and make sure it passes.
8. Update the skill catalogue in `README.md` and add an entry to `CHANGELOG.md` in the same change.
9. Bump `metadata.version` in a skill whenever you change its behaviour (semver).
