---
name: sandhata-python
description: >-
  Sandhata's Python engineering standard: how to write, debug, test, lint,
  secure and ship Python code (services, libraries, scripts) the Sandhata way.
  Use when working on, or answering any question about, Python code (.py files,
  pyproject.toml), even if the user doesn't mention Python. Load it before
  answering or investigating, also for a quick question. Covers finding out why
  code or a test fails, hangs, is slow or is flaky, and fixing it; writing or
  changing code; the best way to write, structure or pass something, or to run
  work concurrently with a limit; adding a dependency; setting up a new Python
  project, pyproject.toml, ruff or uv; pytest; async code; errors, logging,
  configuration and secrets; and reviewing Python changes (for a PR or diff, use
  sandhata-code-review as well). Not for notebooks-only data exploration, the
  Docker build pipeline (use sandhata-docker-build) or other languages in the
  same repository.
metadata:
  owner: ai-practice
  version: 0.4.3
  status: draft
  model-tier: adaptive
  adoption: optional
---

# Sandhata Python standard

This standard comes from the conventions in Sandhata's reference codebases (a voice AI platform and a security-sensitive SDK) and established community practice. `references/sources.md` lists what came from where.

## Model

This skill's tier is **adaptive** (`docs/model-policy.md` in the skills repo):
- **Advanced model** (Claude Opus or Fable, or the organisation's most capable OpenAI model) for designing or planning a change, anything touching auth, tenancy, secrets, money, migrations or concurrency, debugging failures that aren't obvious, and multi-module refactors.
- **Standard model** (Claude Sonnet or equivalent) for well-specified changes with a clear plan: implementing a defined behaviour, writing its tests, docs, config and dependency bumps.
- If a routine task turns out to touch one of the advanced areas, stop and say so. Hand it to an advanced-model agent (`sandhata-planner` to re-plan) if your tool allows, or ask the user to switch models.

## Rule zero: the repository wins

Before you write anything, **read the repo's own rules and follow them where they differ from this skill**. Look for:

- `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md` and the README of the package you're touching
- `ruff.toml` / `pyproject.toml` `[tool.ruff]`, `Makefile`, CI workflows, `.pre-commit-config.yaml` or `.githooks/`
- how dependencies are pinned (`uv.lock`, or `requirements.in` → hashed `requirements.txt`)

Run the repo's own commands (`make lint test APP=…`, `uv run pytest`, …) rather than inventing new ones. This skill covers what a repo leaves unsaid, and it's the default for new projects.

## Core rules

**Toolchain**
1. **Use uv** for environments, running and locking: `uv run …`, `uv add …`, `uvx ruff@<pinned>`. Don't `pip install` into a global interpreter.
2. **Use ruff format** (Black-compatible, line length 88) as the house style. The ruff version is **pinned** everywhere it runs (CI, Makefile, hooks), and upgrading it is its own PR. Don't hand-format to please a reviewer.
3. **Use ruff check** as the linter. The minimum is the error-class rules (`E9`, `F63`, `F7`, `F82`). New projects start from the wider set in `assets/ruff.toml`. Widening rules in an existing repo is a separate change that fixes or baselines the existing findings.
4. **Python version:** a deployable service targets the exact minor version of its container image (3.11 or later). A library declares the oldest version it supports in `requires-python` and is tested on it.

**Code**
5. **Type-hint every public function** (parameters and return). In code that supports 3.10, add `from __future__ import annotations`. Prefer `X | None` over `Optional[X]` in new code.
6. **Write docstrings for public modules, classes and functions.** Say what the thing does, what it returns and what it raises, not how it works.
7. **Write a comment only when the code can't explain itself.** Keep it short. **No issue or PR numbers in code comments**: they belong in the commit message and changelog.
8. **Log, don't print.** Use `_log = logging.getLogger(__name__)` in application and library code (`print` is fine only in CLIs and scripts). Include the request or call ID. **Never log secrets, tokens, or personal or client data** (speech, phone numbers, emails) at INFO or above.
9. **Make errors typed and safe.** Raise specific exception classes that carry structured fields (`kind`, `status`), not bare `Exception`. Use `raise … from None` when the chained error could leak a URL, a credential or upstream text. Callers and models get a **generic message in the app's normal error shape**, and the detail goes to the log. Never swallow an error silently, especially on a security or audit path.
10. **Every outbound network call has a timeout.** Don't follow redirects on requests that carry credentials. Strip user, password and query from URLs before putting them in errors or logs.
11. **Configuration comes from the environment**, with a safe local default in `.env.example`. **Secrets come from the environment or a secret manager, never from CLI flags, code or committed files.** A service that can't run without a variable fails at startup rather than running on a default.
12. **Represent money as integer minor units** (pence or cents) or `decimal.Decimal`, never `float`.
13. **Use `pathlib`, context managers and explicit encodings** (`open(p, encoding="utf-8")`), and use `subprocess.run([...], check=True)` with a list, never `shell=True` on input you didn't write.

**Tests** (details in `references/testing.md`)
14. **Use pytest.** Tests live in the package's `tests/`, and shared fixtures go in `tests/conftest.py`.
15. **Unit tests never touch the network or a real database**: stub them with fixtures or `monkeypatch`. **Integration tests** run against the real dependency, such as a migrated throwaway Postgres or the real sidecar, and are skipped unless an opt-in environment variable is set.
16. **Test integrations against the real thing.** A hand-written mock of the system you integrate with isn't enough on its own.
17. **Unit test coverage is 100%**, both on changed lines and for the package total. Reviews flag anything below that. A bug fix comes with a test that fails without it.
18. **Tests generate their own keys and secrets.** Never use real credentials, even in fixtures.

**Dependencies and supply chain** (details in `references/security-and-dependencies.md`)
19. **Pin every dependency.** Use a committed `uv.lock`, or `requirements.in` compiled to a hashed `requirements.txt` that you never edit by hand. Review lockfile diffs like code.
20. **Keep libraries lean.** Use zero or few runtime dependencies, and put framework integrations behind optional extras.
21. **CI runs a secret scan, SAST (Semgrep) and `pip-audit`.** A suppression (`# nosemgrep: <rule>`, an ignored advisory) carries its reason on the same line.
22. **Never weaken a security check or invariant to make a test pass.**

## Workflow

1. **Orient.** Apply rule zero: read the repo rules, find the lint and test commands, and note the Python version and how dependencies are pinned.
2. **Plan the change, including its tests.** For a bug, write the failing test first.
3. **Implement**, following the core rules. Keep functions small, and make side effects (I/O, network, time) injectable so they can be tested.
4. **Format, lint and test** with the repo's own commands, for example:
   ```bash
   uvx ruff@<pinned> format . && uvx ruff@<pinned> check .
   uv run pytest -q
   ```
5. **Update the docs in the same change.** That covers the package README or ARCHITECTURE when behaviour, endpoints, configuration or structure change, `.env.example` for new variables, and the CHANGELOG where the repo keeps one.
6. **Self-review** against the definition of done below.
7. **Independent review before push.** Follow the `sandhata-review-before-push` skill: a reviewer subagent on a different (preferably advanced) model reviews your diff. Fix every BLOCKER and MAJOR, repeat until clean, then commit and push with the review recorded in the PR.

## Definition of done (Python change)

- [ ] Follows the repo's own rules, and this skill where the repo is silent
- [ ] `ruff format --check` and `ruff check` are clean with the pinned version
- [ ] Tests added or updated, with 100% unit test coverage. A bug fix has a regression test. The suite passes.
- [ ] No `print` in app code, and no secrets or personal data in logs or errors
- [ ] Outbound calls have timeouts, and errors are typed and give callers a generic message
- [ ] New environment variables are in `.env.example` and the deploy config, and new secrets are in the secret manager
- [ ] Dependencies are pinned, and the lockfile change is reviewed
- [ ] Docs and changelog updated
- [ ] Independent pre-push review by a reviewer subagent is clean and recorded in the PR

## References: read when needed

- `references/project-setup.md`: when **creating a new project**, adding pyproject, ruff, uv or Makefile setup, or choosing a layout
- `references/testing.md`: when **writing or restructuring tests, or finding a flaky one**, fixtures, integration-test gating or coverage
- `references/errors-logging-config.md`: when writing **error handling, logging, configuration, secrets, HTTP clients or async code**, or debugging a hang, a timeout or slow code
- `references/security-and-dependencies.md`: when **adding or upgrading dependencies**, touching CI security checks or containers
- `references/sources.md`: where each rule comes from
- `assets/pyproject.toml`, `assets/ruff.toml`: starting templates for new projects
