# Changelog

This file records every notable change to the skills library. Versions follow [Semantic Versioning](https://semver.org/). The library version lives in `.claude-plugin/plugin.json`.

## [0.1.0] - 2026-12-15

### Added
- Repository skeleton: README, contributing guide, governance and authoring guide.
- Setup guides for Claude, OpenAI Codex / ChatGPT, Cursor and GitHub Copilot.
- `scripts/install.sh`, `scripts/validate_skills.py`, `scripts/package_skills.sh`.
- Claude Code plugin and marketplace manifests.
- CI workflow that validates every skill on each PR.
- `sandhata-python` (draft): the Sandhata Python standard, based on the Sandhata's reference codebases codebases plus community practice, with references for project setup, testing, errors/logging/config and security/dependencies, and starter `pyproject.toml` / `ruff.toml` templates.
- Starter skills (draft): `sandhata-code-review`, `sandhata-secure-ai-usage`.
- Skill template under `templates/skill-template`.
