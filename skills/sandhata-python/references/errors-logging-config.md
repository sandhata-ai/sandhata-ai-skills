# Errors, logging, configuration and HTTP clients

## Exceptions

Define a small hierarchy per package with **structured fields**, so callers can branch without parsing messages:

```python
class UpstreamError(RuntimeError):
    """The upstream refused or could not complete a request.

    kind is "unreachable", "status" (status holds the HTTP code) or "malformed".
    """

    def __init__(
        self, message: str, kind: str | None = None, status: int | None = None
    ):
        super().__init__(message)
        self.kind = kind
        self.status = status
```

Rules:
- Raise the most specific built-in base that fits (`PermissionError`, `ValueError`, `RuntimeError`), and subclass it.
- Use **`raise … from None`** when the original exception text could contain a credentialed URL, a token or upstream content. Log the original at WARNING or DEBUG instead.
- At a service boundary (API handler, tool callback, model-facing reason), return the app's **normal error shape with a generic message**. Raw exception text never reaches a caller or an LLM.
- **Never `except Exception: pass`.** If a failure is deliberately non-fatal (for example a telemetry exporter), log it once and say why in a comment.
- Errors on an evidence, audit or security path are **never swallowed**. If you can't record something, the operation fails.

## Logging

```python
import logging

_log = logging.getLogger(__name__)

_log.info("call started", extra={"call_id": call_id})
```

- One module-level logger, named after the module or package. Configure handlers only in the application entry point, never in a library.
- **Include the request or call ID** on every line of a request path.
- **Never log** secrets, tokens, passwords, connection strings, caller speech or transcripts, phone numbers, emails or client data at INFO or above. Mask them if they must appear at DEBUG.
- Use `%s` formatting arguments (`_log.warning("failed: %s", err)`), not f-strings, so arguments are only rendered when the line is emitted.
- `print` is for CLIs and scripts only.

## Configuration and secrets

- Read configuration from **environment variables** in one module (for example `settings.py` or `config.py`). The rest of the code imports typed values from it. Pydantic Settings or a dataclass both work.
- Every variable has an entry in `.env.example` with a **safe local default**, and an entry in each environment's deploy config.
- **Secrets** come from the environment, injected from the secret manager (`NAME=secret:<name>` style references in deploy config), **never from CLI flags** (visible in `ps` and shell history), code or committed files.
- Variables a service can't run without are listed (for example `REQUIRED_ON_CLOUD_RUN`), and the service **refuses to start** when one is missing in a deployed environment, rather than running on a default.
- When you add a variable, mention it in the PR description so production gets it before release.

## HTTP and other outbound calls

```python
with urllib.request.urlopen(req, timeout=self.timeout) as res:  # stdlib
    ...
httpx.get(url, timeout=10.0, follow_redirects=False)  # httpx
```

- **Every call has a timeout.** No exceptions, including health checks and retries.
- **Don't follow redirects** on requests that carry credentials or tokens, because a redirect can hand them to another host.
- **Cap response sizes** when reading untrusted upstreams.
- Before a URL goes into a log or error message, strip user, password, query and fragment:

```python
from urllib.parse import urlsplit, urlunsplit


def shown(url: str) -> str:
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc.rpartition("@")[2], p.path, "", ""))
```

- Retries use bounded attempts with backoff, and only for idempotent operations.

## Async

- Don't block the event loop. Wrap blocking I/O in `asyncio.to_thread`, or use an async client.
- Apply timeouts with `asyncio.timeout(…)` (3.11+) or the client's own timeout.
- Cancel and await background tasks on shutdown. Don't leave orphaned tasks.
- **Limit how much runs at once.** A `TaskGroup` waits for its tasks and cancels the rest when one fails. It raises an `ExceptionGroup`, so catch it with `except*`:

```python
async def sync_all(client: httpx.AsyncClient, tenant_ids: Iterable[str]) -> None:
    """Sync every tenant, at most five at a time."""
    limit = asyncio.Semaphore(5)

    async def sync(tenant_id: str) -> None:
        async with limit:
            await sync_tenant(client, tenant_id)

    async with asyncio.TaskGroup() as tasks:  # 3.11+
        for tenant_id in tenant_ids:
            tasks.create_task(sync(tenant_id))
```

- Looking for a hang: check first for a call without a timeout or a blocking call in async code. `PYTHONASYNCIODEBUG=1` logs calls that block the loop, and `faulthandler.dump_traceback_later(30)` shows the line of a blocking call or stuck thread. It can't see a coroutine that is waiting for something: for that, print every task with `for task in asyncio.all_tasks(): task.print_stack()`.

## Slow code

Measure before you change anything, with `python -m cProfile -s cumulative` or the repo's own profiler. Most slow services wait on I/O: look for queries or requests inside a loop before tuning Python code. Give the numbers before and after in the PR.
