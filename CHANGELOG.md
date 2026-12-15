# Changelog

This file records every notable change to the skills library. Versions follow [Semantic Versioning](https://semver.org/). The library version lives in `.claude-plugin/plugin.json`.

## [0.2.0] - 2026-12-15

### Changed
- `sandhata-code-review` 0.2.0: every review is adversarial. It posts one short verdict summary (approved or changes requested, and why) and puts every finding inline. Coverage below 100% is a blocker, and so are hard-coded secrets and committed `.env` or key files. Added references: an adversarial method, a hardening checklist taken from an internal product hardening backlog, posting to GitHub and other platforms, and sources. Added scripts: `check_pr_hygiene.py` (secrets and forbidden files in added lines) and `coverage_gate.py` (total and changed-line coverage from coverage.py JSON or LCOV).
- `sandhata-python` 0.2.0: the unit test coverage standard is now 100%.
- CI runs the script tests and scans this repo for secrets and env files.

### Added
- `tests/test_review_scripts.py`: tests for both review scripts.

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
