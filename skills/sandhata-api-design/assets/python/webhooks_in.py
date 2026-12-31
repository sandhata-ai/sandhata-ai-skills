"""Receive webhooks: check the signature, store the event, answer, and process it afterwards.

This checks Standard Webhooks signatures (pip install standardwebhooks). For a provider with a format
of its own, use its library in `event_id_of`, on the same raw bytes.
"""

import logging
from collections.abc import Callable, Mapping, Sequence
from datetime import timedelta
from http import HTTPStatus
from typing import Any, Final

from fastapi import APIRouter, Request, Response
from psycopg import Connection
from psycopg_pool import ConnectionPool
from standardwebhooks import Webhook, WebhookVerificationError
from starlette.concurrency import run_in_threadpool

from .problems import ProblemError

logger = logging.getLogger(__name__)

MAX_BODY: Final = 1_000_000  # bytes. ADAPT: the largest event that the provider sends
MAX_ATTEMPTS: Final = 8  # the waits double from 1 minute: about 2 hours in all
# Longer than one event can take. If a worker dies, others take over its event after this.
LEASE: Final = timedelta(minutes=5)

# Changes our database, in the transaction that also marks the event as done.
Change = Callable[[Connection[Any]], None]

router = APIRouter()


async def read_body(request: Request, limit: int = MAX_BODY) -> bytes:
    """Read the raw body, and stop as soon as it's too large."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise ProblemError(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                "too-large",
                "The event is too large",
            )
    return bytes(body)


def event_id_of(body: bytes, headers: Mapping[str, str], secrets: Sequence[str]) -> str:
    """Return the event's ID if one of our secrets signed it. During a rotation there are two."""
    for secret in secrets:
        try:
            Webhook(secret).verify(body, dict(headers), json_parse=False)
        except WebhookVerificationError:
            continue
        return headers["webhook-id"]
    raise ProblemError(
        HTTPStatus.UNAUTHORIZED, "bad-signature", "The signature isn't valid"
    )


def _store(pool: ConnectionPool, source: str, event_id: str, body: bytes) -> None:
    with pool.connection() as conn:
        conn.execute(
            "insert into webhook_inbox (source, event_id, body) values (%s, %s, %s)"
            " on conflict do nothing",
            (source, event_id, body),
        )


@router.post("/webhooks/{source}", status_code=202, response_class=Response)
async def receive(source: str, request: Request) -> Response:
    """Accept an event. The 202 goes out only once the event is saved.

    ADAPT: at startup, set app.state.webhook_secrets to the secrets of each source, from the secret
    manager, and app.state.pool to the pool of the `app` login.
    """
    secrets: Mapping[str, Sequence[str]] = request.app.state.webhook_secrets
    body = await read_body(request)
    event_id = event_id_of(body, request.headers, secrets.get(source, ()))
    await run_in_threadpool(_store, request.app.state.pool, source, event_id, body)
    return Response(status_code=202)


def process_next(pool: ConnectionPool, handle: Callable[[str, bytes], Change]) -> bool:
    """Process one stored event, and return False if none is due. Call it in a loop, in a worker.

    `handle(source, body)` first does what's slow, such as reading the current state from the
    provider, while no transaction is open. It returns a function that makes the change:
    `change(conn)`. That runs in one transaction with the note that the event is done, so it takes
    effect once. Whatever `handle` does itself can happen twice.

    Events arrive in any order, so apply the current state, or skip what's older than ours. `conn` is
    signed in as `worker`: set app.tenant_id first, and check that each update changed a row.
    """
    # The attempt is counted before the work starts. So an event that kills its worker, or whose
    # transaction can't be committed, is also given up in the end, and doesn't block the others.
    with pool.connection() as conn:
        row = conn.execute(
            "update webhook_inbox set attempts = attempts + 1, next_attempt_at = now() + %s"
            " where (source, event_id) = ("
            "   select source, event_id from webhook_inbox"
            "   where next_attempt_at <= now() and processed_at is null"
            "   order by next_attempt_at limit 1 for update skip locked)"
            " returning source, event_id, body, attempts",
            (LEASE,),
        ).fetchone()
    if not row:
        return False
    source, event_id, body, attempt = row
    try:
        if attempt > MAX_ATTEMPTS:
            raise RuntimeError("The last attempt ended without a result")
        change = handle(source, bytes(body))
        with pool.connection() as conn:
            change(conn)
            done = conn.execute(
                "update webhook_inbox set processed_at = now(), next_attempt_at = null,"
                " last_error = null where source = %s and event_id = %s and attempts = %s",
                (source, event_id, attempt),
            )
            if done.rowcount != 1:  # this undoes the change too
                raise RuntimeError("Another worker has taken over this event")
    except Exception as exc:
        _failed(pool, source, event_id, attempt, type(exc).__name__)
    return True


def _failed(
    pool: ConnectionPool, source: str, event_id: str, attempt: int, error: str
) -> None:
    """Plan the next attempt, or give up. An error's text can hold data, so we keep its type."""
    given_up = attempt >= MAX_ATTEMPTS
    wait = None if given_up else timedelta(minutes=2 ** (attempt - 1))
    with pool.connection() as conn:
        saved = conn.execute(
            "update webhook_inbox set last_error = %s, next_attempt_at = now() + %s::interval"
            " where source = %s and event_id = %s and attempts = %s and processed_at is null",
            (error, wait, source, event_id, attempt),
        ).rowcount
    if not saved:
        # The connection broke after the commit, so the event is done. Or another worker has it.
        logger.warning(
            "Webhook %s from %s: %s, no retry needed", event_id, source, error
        )
        return
    logger.log(
        logging.ERROR if given_up else logging.WARNING,
        "Webhook %s from %s failed with %s, attempt %d%s",
        event_id,
        source,
        error,
        attempt,
        ", given up" if given_up else "",
    )
