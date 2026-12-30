# Testing standard (pytest)

## Layout

```
<package-or-app>/
├── tests/
│   ├── conftest.py          # shared fixtures, autouse resets of global state
│   ├── test_<module>.py     # unit tests: no network, no database
│   └── integration/
│       ├── conftest.py      # real dependencies; skipped unless opted in
│       └── test_<flow>.py
```

Set `testpaths = ["tests"]` in `[tool.pytest.ini_options]`.

## Unit tests

- **No network, no database, no real clock dependency.** Inject or stub them with fixtures and `monkeypatch`.
- Arrange, act, assert. Each test should fail for one reason.
- **Name tests after behaviour:** `test_refund_over_original_charge_is_rejected`, not `test_refund_2`.
- Use `@pytest.mark.parametrize` for input tables instead of loops inside a test.
- **Reset global state with autouse fixtures.** If code caches something (permissions, settings, clients), add an autouse fixture that clears the cache before and after each test. The test order must never matter.

```python
@pytest.fixture(autouse=True)
def fresh_permissions(monkeypatch):
    """Resolve permissions from the built-in catalogue instead of the database."""
    monkeypatch.setattr(
        permission_service, "_load", lambda role, org: default_grants(role)
    )
    PERMISSION_CACHE.clear()
    yield
    PERMISSION_CACHE.clear()
```

- Patch **where a name is looked up**, not where it's defined (`monkeypatch.setattr(mymodule, "now", fake_now)`).
- For time-dependent code, inject a clock or use a time-freezing library. Never `sleep` in a unit test.

## Integration tests

- Run against the **real dependency**: a migrated, throwaway Postgres, the real sidecar process, a local container. A hand-written stand-in alone doesn't prove the integration. To test the migrations themselves, use `sandhata-db-migrations`.
- **Opt in with an environment variable** so a plain `pytest` stays fast and offline:

```python
# tests/integration/conftest.py
import os
import pytest

if os.environ.get("APP_INTEGRATION") != "1":
    pytest.skip("integration tests need APP_INTEGRATION=1", allow_module_level=True)
```

- Start external processes in a **session-scoped fixture** on a free port (`--port 0` or bind to port 0). Wait for their readiness line, `yield` connection details, then `terminate()` and `wait(timeout=…)`.
- **Clean up every row or file you create**, or create a fresh database or temp directory per session (`tempfile.mkdtemp`).
- **Mint test keys and secrets inside the fixture.** Never read real credentials.
- Where the system has a reference implementation (for example a verifier in another language), check the output against it.
- A test that is skipped hasn't passed. CI should confirm the integration job actually ran its tests.
- For tests against the whole running system (browser, API, contract, load), use `sandhata-test-automation`.

## Regression tests

A bug fix includes a test that **fails on the old code** and passes on the fix. Say so in the PR.

## Coverage

```bash
uv run pytest -q --cov=<pkg> --cov-report=term:skip-covered --cov-report=html
```

- **The Sandhata standard is 100% unit test coverage**, both on the changed lines and for the package total. Reviews (the `sandhata-code-review` skill) flag anything below that.
- Every line you add must be exercised by a unit test that asserts on its behaviour. Running a line without asserting anything doesn't count as testing it.
- Code that genuinely can't run under unit tests (for example `if __name__ == "__main__":`) is excluded explicitly in the coverage config, with a comment saying why. Never hide real logic this way.
- Changes to auth or multi-tenant scoping include a test that **another tenant's user can't reach the data**.

## Flakiness

- **Reproduce it before you fix it,** by repeating the one test: `for i in $(seq 50); do uv run pytest -q <test> || break; done`. If it only fails in the full suite, look for state shared between tests.
- The usual causes are time, ordering, shared state and the network. Don't assert that something took less than a number of milliseconds. Pass the clock in instead.
- A timeout on a loaded CI machine isn't a product failure. Use generous timeouts in tests and deterministic waits (readiness lines, polling with a deadline).
- Fix or quarantine a flaky test with an issue link in the PR. Never leave it to fail randomly.
