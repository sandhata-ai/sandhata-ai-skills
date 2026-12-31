# Project setup

## Choose the shape

| Kind | Layout | Dependencies | Example |
|---|---|---|---|
| **Library / SDK** (published or shared) | `pyproject.toml` + `<pkg>/` or `src/<pkg>/` + `tests/` | `[project.dependencies]` kept minimal, optional extras, committed `uv.lock` | a security-sensitive SDK's Python client |
| **Deployable service** (API, worker) | `apps/<app>/` with `app/` or `<pkg>/`, `tests/`, `tests/integration/`, `Dockerfile` | `requirements.in` → `requirements.txt` (hashed) **or** pyproject + `uv.lock` | `apps/api`, `apps/worker` in a monorepo |
| **Script / tool** | one file, or `scripts/` | stdlib only if possible. Otherwise PEP 723 inline metadata (`# /// script`), run with `uv run` | a repo's `scripts/secret_scan.py` |

In a monorepo, each app keeps its own dependency file and tests. One root `ruff.toml` applies everywhere unless an app overrides it.

## New library: steps

```bash
uv init --lib my-package          # creates pyproject.toml, src/ layout
cp <skill>/assets/ruff.toml .      # house lint and format settings
uv add --dev pytest pytest-cov     # dev tools go in [dependency-groups]
uv run pytest
```

Start from `assets/pyproject.toml` and adjust the name, version, `requires-python`, extras and entry points.

- `requires-python` is the oldest version you actually test.
- Framework integrations (LangChain, CrewAI, OpenAI Agents, …) go in **optional extras**, never in core dependencies, so a user installs only what they use.
- Expose the public API explicitly with `__all__` in the package `__init__.py`.

## New service: steps

1. Pin the Python version to match the Dockerfile base image, for example `python:3.11-slim@sha256:…`, pinned **by digest**.
2. Choose how to pin dependencies:
   - **uv project:** `uv add <pkg>`, and commit `uv.lock`.
   - **Hashed requirements** (reference-codebase style): edit `requirements.in`, then run
     `uv pip compile requirements.in -o requirements.txt --generate-hashes --universal --python-version 3.11`.
     Never edit `requirements.txt` by hand.
3. Add `tests/` (unit tests, no I/O) and `tests/integration/` (gated by an environment variable, see testing.md).
4. Add `.env.example` with a safe local default for every variable.
5. If it serves an HTTP API, generate and commit its `openapi.json`, and check it in CI: `openapi-setup.md` in `sandhata-api-design` has the steps.
6. In the container, run as an unprivileged user (for example uid 10001) with the application files owned by root. Write only to `/tmp` or a directory you `chown` explicitly.

## Makefile targets (recommended names)

Keep one entry point per action so that people, CI and AI agents all run the same thing:

| Target | Does |
|---|---|
| `make format` | `ruff format` (pinned version) |
| `make lint` | `ruff check` + `ruff format --check`: exactly what CI runs |
| `make test` | unit tests |
| `make coverage` | unit tests with `--cov … --cov-report=term:skip-covered --cov-report=html` |
| `make test-integration` | migrate a throwaway DB, then run `tests/integration` with the opt-in variable set |
| `make lock` | regenerate pinned dependencies (`UPGRADE=1` to bump) |
| `make hooks` | point git at the repo's hooks (secret scan, format check, tests) |

Pin the ruff version in one variable, for example `RUFF := uvx ruff@0.x.y`, and use the same version in CI.

## Git hygiene

- Record formatting-only commits in `.git-blame-ignore-revs`.
- Don't commit `.env`, keys, `*.pem` or service-account JSON. Add them to `.gitignore`, and let the secret scan catch mistakes.
