"""Carry out a request once, however often it's sent, and give each repeat the first answer.

    @app.post("/v1/refunds", status_code=201, response_model=Refund)
    def create_refund(refund: RefundIn, key: IdempotencyKey, caller: Caller) -> Response:
        content = refund.model_dump_json(exclude_unset=True).encode()
        request = KeyedRequest(caller.tenant_id, str(caller.user_id), "refunds.create", key, content)
        with tenant_transaction(pool, caller) as conn:
            reply = run_once(conn, request, lambda: refund_invoice(conn, refund))
        return reply.response()

`response_model` keeps the answer in the OpenAPI file. `exclude_unset` leaves out defaults: otherwise a
new optional field turns a repeat from before the deploy into "a different request".

The change and the stored answer are in one transaction: both are saved, or neither. That's true only
for this database. Give a payment provider its own key, from `provider_key`, so that a repeat after a
crash doesn't pay twice.
"""

from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from http import HTTPStatus
from typing import Annotated, Any, Final
from uuid import UUID

from fastapi import Depends, Header, Response
from psycopg import Connection
from psycopg.pq import TransactionStatus

from .problems import ProblemError

MAX_KEY_LENGTH: Final = 255


def idempotency_key(
    idempotency_key: Annotated[
        str,
        Header(
            max_length=MAX_KEY_LENGTH,
            pattern=r'^("[!#-\[\]-~]+"|[!#-\[\]-~]+)$',
            description="A new UUID for each action. Send the same one when you repeat it.",
        ),
    ],
) -> str:
    """Read the header. The draft standard puts the key in quotes, and most clients don't."""
    return idempotency_key.strip('"')


IdempotencyKey = Annotated[str, Depends(idempotency_key)]


@dataclass(frozen=True, slots=True)
class KeyedRequest:
    """Whose request this is, and what it asks for.

    `content` is everything that decides the effect: the validated body, and IDs from the path.
    """

    tenant_id: UUID
    caller: str
    operation: str
    key: str
    content: bytes

    def _digest(self, purpose: str) -> bytes:
        parts = (purpose, str(self.tenant_id), self.caller, self.operation, self.key)
        # The lengths keep ("ab", "c") and ("a", "bc") apart.
        return sha256("".join(f"{len(p)}:{p}" for p in parts).encode()).digest()

    def lock_number(self) -> int:
        """The number of this key's lock in Postgres."""
        return int.from_bytes(self._digest("lock")[:8], "big", signed=True)

    def provider_key(self) -> str:
        """The key to send on to a provider: the same for each repeat, different for each caller."""
        return self._digest("provider").hex()


@dataclass(frozen=True, slots=True)
class Reply:
    """A successful answer. Raise an exception for an error, so that nothing is saved."""

    status: int
    body: bytes
    location: str | None = None  # the address of the new record, for a 201
    repeated: bool = False

    def response(self) -> Response:
        """Turn it into the HTTP answer."""
        headers = {"Idempotency-Replayed": "true"} if self.repeated else {}
        if self.location:
            headers["Location"] = self.location
        return Response(self.body, self.status, headers, "application/json")


def run_once(
    conn: Connection[Any], request: KeyedRequest, work: Callable[[], Reply]
) -> Reply:
    """Run `work` for a new key, or return the stored answer. Call it inside a transaction."""
    locked = conn.execute(
        "select pg_try_advisory_xact_lock(%s)", (request.lock_number(),)
    ).fetchone()
    if conn.info.transaction_status != TransactionStatus.INTRANS:
        raise RuntimeError(
            "Call run_once inside a transaction; without one it's no lock"
        )
    if not (locked and locked[0]):
        raise ProblemError(
            HTTPStatus.CONFLICT,
            "request-in-progress",
            "The first request with this Idempotency-Key is still running",
            headers={"Retry-After": "2"},
        )
    # This lock lasts until the commit. So from here on, either the first request's row is visible
    # or there is none. That needs read committed, which is Postgres's default.
    fingerprint = sha256(request.content).digest()
    where = (request.tenant_id, request.caller, request.operation, request.key)
    row = conn.execute(
        "select fingerprint, status, body, location from idempotency_keys"
        " where tenant_id = %s and caller = %s and operation = %s and key = %s",
        where,
    ).fetchone()
    if row:
        if bytes(row[0]) != fingerprint:
            raise ProblemError(
                HTTPStatus.UNPROCESSABLE_ENTITY,
                "idempotency-key-reused",
                "This Idempotency-Key was used for a different request",
            )
        return Reply(row[1], bytes(row[2]), row[3], repeated=True)
    reply = work()
    if not 200 <= reply.status < 300:
        raise ValueError("Raise an exception for an error; don't return it as a Reply")
    conn.execute(
        "insert into idempotency_keys"
        " (tenant_id, caller, operation, key, fingerprint, status, body, location)"
        " values (%s, %s, %s, %s, %s, %s, %s, %s)",
        (*where, fingerprint, reply.status, reply.body, reply.location),
    )
    return reply
