# Sources

This skill was put together in December 2026 from Sandhata's internal reference codebases, then extended with widely adopted community practice. All the text here is original. No published skill was copied.

## Sandhata reference codebases

**Voice AI platform**: a multi-app service (FastAPI services and workers)
- Root `ruff.toml`: ruff format, line length 88, `py311`, error-class lint rules, ruff version pinned everywhere it runs
- `Makefile`: `uv run` for tests, `make lint/format/test/coverage/test-integration/lock/hooks`
- Dependencies: `requirements.in` → hashed `requirements.txt` via `uv pip compile --generate-hashes`
- Tests: unit tests with no network or DB; integration tests against a real migrated Postgres, gated by an opt-in environment variable; autouse fixtures that reset caches
- CI: secret scan (pre-commit and CI), Semgrep on new findings, `pip-audit`, Trivy, weekly rescan
- Definition of done: logger with call ID and no personal data at INFO, generic error shape, env vars in `.env.example` and deploy config, required secrets fail at startup, regression test per bug fix, docs updated
- Containers: base image pinned by digest, non-root user

**a security-sensitive SDK** (`a security-sensitive SDK`): a security-sensitive SDK with a Python client
- `pyproject.toml`: zero runtime dependencies, framework integrations as optional extras, `requires-python` set by the strictest dependency
- `uv run --extra test pytest` against the **real** sidecar process (no hand-written mocks of the integrated system)
- Typed exceptions with structured fields, `raise … from None` to avoid leaking credentials, URLs stripped before they're shown
- Every outbound call has a timeout, and no redirects are followed when credentials are present
- Comments only when the code can't explain itself, and no issue numbers in comments
- Secrets from the environment, never from flags, and tests mint their own
- Money as integer minor units
- Security invariants are never weakened to make a test pass

## Community practice consulted

- Trail of Bits, *modern-python* skill (github.com/trailofbits/skills, CC BY-SA 4.0): an influence on the uv-first workflow, PEP 723 scripts and the security-tooling checklist. No text was reused.
- Seth Hobson, *python-development* skills (github.com/wshobson/agents, MIT): an influence on the test naming, parametrisation and coverage guidance.
- Official docs: uv, ruff, pytest, and the Python Packaging User Guide (PEP 621, PEP 723, PEP 735).

## Updating this skill

When a reference codebase changes a convention (for example widens its ruff rules or adopts a type checker), update the matching rule here, bump `metadata.version`, and record the change in the repo `CHANGELOG.md`.
