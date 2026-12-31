"""Send webhooks to addresses that customers choose: signed, repeated, and never into our network.

The request that changes something calls `enqueue` in the same transaction. A worker calls `run`. Signatures follow Standard Webhooks (pip install standardwebhooks).
"""

import ipaddress
import json
import logging
import secrets
import socket
import ssl
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any, Final
from urllib.parse import urlsplit
from uuid import UUID

import httpcore
from psycopg import Connection
from psycopg_pool import ConnectionPool
from standardwebhooks import Webhook

logger = logging.getLogger(__name__)

# The wait after each failed attempt: 10 attempts in about 3 days, as Standard Webhooks suggests.
WAITS: Final = tuple(
    timedelta(seconds=s)
    for s in (5, 300, 1800, 7200, 18000, 36000, 50400, 72000, 86400)
)
TIME_LIMIT: Final = (
    20.0  # seconds for one attempt, from the name lookup to the status line
)
THREADS: Final = 40  # attempts at the same time in one worker
# At the same time, over all workers. Without these, one slow customer takes all the threads.
PER_ENDPOINT: Final = 5
PER_TENANT: Final = 10
# Longer than an attempt can take. If a worker dies, others take over its deliveries after this.
LEASE: Final = timedelta(seconds=TIME_LIMIT + 60)
SWEEP: Final = 60.0  # seconds between two looks for what `_give_up_leftovers` describes


# 1. Putting an event in the outbox ---------------------------------------------------------------


def enqueue(
    conn: Connection[Any], tenant_id: UUID, event_type: str, data: dict[str, Any]
) -> str:
    """Write one delivery for each of this tenant's endpoints that wants the event."""
    message_id = f"msg_{secrets.token_hex(16)}"
    body = {
        "type": event_type,
        "timestamp": datetime.now(UTC).isoformat(),
        "data": data,
    }
    conn.execute(
        "insert into webhook_deliveries (tenant_id, endpoint_id, message_id, body)"
        " select tenant_id, id, %s, %s from webhook_endpoints"
        " where tenant_id = %s and disabled_at is null and %s = any(event_types)",
        (message_id, json.dumps(body, separators=(",", ":")), tenant_id, event_type),
    )
    return message_id


def send_again(
    conn: Connection[Any], tenant_id: UUID, delivery_id: UUID
) -> UUID | None:
    """Send a finished delivery once more, when the customer asks for it.

    It's a new row with all its attempts, and the same message ID, so that a receiver that has the
    event drops it. Returns None if there's nothing to send: not this tenant's, still waiting, or
    the endpoint is off.
    """
    row = conn.execute(
        "insert into webhook_deliveries (tenant_id, endpoint_id, message_id, body)"
        " select d.tenant_id, d.endpoint_id, d.message_id, d.body from webhook_deliveries d"
        " join webhook_endpoints e on e.tenant_id = d.tenant_id and e.id = d.endpoint_id"
        " where d.tenant_id = %s and d.id = %s and d.next_attempt_at is null"
        " and e.disabled_at is null returning id",
        (tenant_id, delivery_id),
    ).fetchone()
    return row[0] if row else None


# 2. Where we may connect to ----------------------------------------------------------------------


class BlockedAddressError(Exception):
    """The address isn't one that we send webhooks to."""


_NAT64: Final = ipaddress.ip_network("64:ff9b::/96")
_PUBLIC_IPV6: Final = ipaddress.ip_network("2000::/3")  # the only part that's in use


def is_public(address: str) -> bool:
    """Say whether this is a public address, also when it wraps an IPv4 address."""
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip in _NAT64:
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        elif ip not in _PUBLIC_IPV6 or ip.sixtofour:  # 6to4 wraps an IPv4 address
            return False
    return ip.is_global and not ip.is_multicast


def check_url(url: str, ports: Iterable[int] = (443,)) -> None:
    """Check an endpoint's URL when a customer saves it, and again before each attempt."""
    try:
        parts = urlsplit(url)
        port = 443 if parts.port is None else parts.port
    except ValueError as exc:
        raise BlockedAddressError("This isn't a valid URL") from exc
    if not url.startswith("https://") or not parts.hostname:
        raise BlockedAddressError("The URL must start with https://")
    if parts.username is not None or parts.password is not None:
        raise BlockedAddressError("The URL can't contain a user name or password")
    if port not in ports:
        raise BlockedAddressError("The URL can't use this port")
    if not url.isascii() or not url.isprintable() or " " in url or "\\" in url:
        raise BlockedAddressError("The URL can only contain plain characters")


class _TimedStream(httpcore.NetworkStream):
    """A connection that ends at a fixed time, however slowly the other side sends."""

    def __init__(self, inner: httpcore.NetworkStream, ends_at: float) -> None:
        self._inner = inner
        self._ends_at = ends_at

    def _left(self) -> float:
        left = self._ends_at - time.monotonic()
        if left <= 0:
            raise httpcore.TimeoutException("The attempt took too long")
        return left

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        return self._inner.read(max_bytes, self._left())

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self._inner.write(buffer, self._left())

    def close(self) -> None:
        self._inner.close()

    def start_tls(
        self,
        ssl_context: ssl.SSLContext,
        server_hostname: str | None = None,
        timeout: float | None = None,
    ) -> httpcore.NetworkStream:
        inner = self._inner.start_tls(ssl_context, server_hostname, self._left())
        return _TimedStream(inner, self._ends_at)


def _look_up(host: str, port: int, time_left: float) -> list[str]:
    """Find a name's addresses. The customer's own server answers this, so it can be slow too."""
    found: list[str] = []

    def ask() -> None:
        try:
            for entry in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
                found.append(str(entry[4][0]))
        except (OSError, UnicodeError):
            found.clear()

    # A lookup can't be stopped. After the time limit it ends by itself, within a minute or so.
    thread = threading.Thread(target=ask, daemon=True)
    thread.start()
    thread.join(max(time_left, 0))
    if thread.is_alive():
        raise httpcore.TimeoutException("The name lookup took too long")
    if not found:
        raise httpcore.ConnectError("The name can't be found")
    return list(dict.fromkeys(found))


class _CheckedBackend(httpcore.NetworkBackend):
    """Look the name up once, check every address, and connect to one of those.

    A check of the name beforehand isn't enough: the name can give another address a moment later.
    """

    def __init__(self, allowed: Callable[[str], bool], ends_at: float) -> None:
        self._allowed = allowed
        self._ends_at = ends_at
        self._inner = httpcore.SyncBackend()

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.NetworkStream:
        addresses = _look_up(host, port, self._ends_at - time.monotonic())
        if not all(self._allowed(address) for address in addresses):
            raise BlockedAddressError("The name points to a private address")
        problem: Exception = httpcore.ConnectError("No address")
        for address in addresses:
            left = self._ends_at - time.monotonic()
            if left <= 0:
                break
            try:
                stream = self._inner.connect_tcp(address, port, min(left, 5.0))
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                problem = exc
                continue
            return _TimedStream(stream, self._ends_at)
        raise problem


# 3. Sending --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Delivery:
    """One attempt that this worker has claimed."""

    tenant_id: UUID
    id: UUID
    endpoint_id: UUID
    url: str
    message_id: str
    body: str
    attempt: int


@dataclass(frozen=True, slots=True)
class Outcome:
    """How an attempt went. `error` is safe to show to the customer."""

    status: int | None = None
    error: str | None = None
    retry_after: timedelta = timedelta(0)

    @property
    def ok(self) -> bool:
        """Only a 2xx counts. A redirect is a failure: the customer updates the URL."""
        return self.status is not None and 200 <= self.status < 300


def _retry_after(value: str) -> timedelta:
    """Read a Retry-After header, in seconds or as a date, at most a day."""
    if value.isascii() and value.isdigit():
        return timedelta(seconds=min(int(value[:9]), 86400))
    try:
        wait = parsedate_to_datetime(value) - datetime.now(UTC)
    except (ValueError, TypeError, OverflowError):
        return timedelta(0)
    return max(timedelta(0), min(wait, timedelta(days=1)))


@dataclass(frozen=True)
class Sender:
    """Sends one attempt. The settings other than the time limit are there for tests."""

    time_limit: float = TIME_LIMIT
    allowed: Callable[[str], bool] = is_public
    ports: Iterable[int] = (443,)
    ssl_context: ssl.SSLContext = field(default_factory=httpcore.default_ssl_context)

    def send(self, delivery: Delivery, keys: Sequence[str]) -> Outcome:
        """Sign and send it. With two keys, during a rotation, it carries both signatures."""
        if not keys:
            raise ValueError("This endpoint has no signing secret")
        now = datetime.now(UTC)
        body = delivery.body.encode()
        signatures = [Webhook(k).sign(delivery.message_id, now, body) for k in keys]
        headers: dict[bytes | str, bytes | str] = {
            "Content-Type": "application/json",
            "User-Agent": "Example-Webhooks/1",  # ADAPT
            "webhook-id": delivery.message_id,
            "webhook-timestamp": str(int(now.timestamp())),
            "webhook-signature": " ".join(signatures),
        }
        backend = _CheckedBackend(self.allowed, time.monotonic() + self.time_limit)
        try:
            check_url(delivery.url, self.ports)
            # A new connection each time, with no proxy settings, redirects or cookies.
            with (
                httpcore.ConnectionPool(
                    self.ssl_context, network_backend=backend
                ) as http,
                http.stream(
                    "POST", delivery.url, headers=headers, content=body
                ) as response,
            ):
                # The answer's body isn't read: it can be endless, and we don't need it.
                names = {name.lower(): value for name, value in response.headers}
                found = names.get(b"retry-after", b"")
                sent = Outcome(
                    response.status, retry_after=_retry_after(found.decode("latin-1"))
                )
        except BlockedAddressError as exc:
            return Outcome(error=str(exc))
        except httpcore.TimeoutException:
            return Outcome(error="No answer within the time limit")
        except (httpcore.NetworkError, httpcore.ProtocolError):
            return Outcome(error="The connection failed")
        return sent


# 4. The worker -----------------------------------------------------------------------------------


def _claim(conn: Connection[Any], free: int) -> list[Delivery]:
    """Take up to `free` due deliveries. No transaction stays open while customers' servers answer."""
    # One worker at a time, for some milliseconds, so that the limits hold over all of them. It never
    # waits for a row, only for the other workers. It looks at every endpoint that's on: with tens of
    # thousands, measure it, and keep a mark on the endpoints that have something waiting.
    conn.execute("set local jit = off")  # compiling takes far longer than the query
    conn.execute("select pg_advisory_xact_lock(hashtext('webhook_deliveries'))")
    rows = conn.execute(
        """
        with busy as (
          select tenant_id, endpoint_id, count(*) as n from webhook_deliveries
          where claimed_until > statement_timestamp() group by tenant_id, endpoint_id
        ), busy_tenants as (
          select tenant_id, sum(n) as n from busy group by tenant_id
        ), endpoints as (
          select e.tenant_id, e.id, e.url, %(per_endpoint)s - coalesce(b.n, 0) as free
          from webhook_endpoints e
          left join busy b on b.tenant_id = e.tenant_id and b.endpoint_id = e.id
          where e.disabled_at is null and coalesce(b.n, 0) < %(per_endpoint)s
        ), waiting as (
          select d.id, d.next_attempt_at, e.tenant_id, e.url,
            row_number() over (partition by e.tenant_id order by d.next_attempt_at)
              + coalesce(t.n, 0) as place
          from endpoints e
          cross join lateral (
            select id, next_attempt_at, row_number() over (order by next_attempt_at) as nth
            from (
              select id, next_attempt_at from webhook_deliveries
              where tenant_id = e.tenant_id and endpoint_id = e.id
                and next_attempt_at <= statement_timestamp()
                and (claimed_until is null or claimed_until <= statement_timestamp())
              order by next_attempt_at limit %(per_endpoint)s
            ) first
          ) d
          left join busy_tenants t on t.tenant_id = e.tenant_id
          where d.nth <= e.free
        ), due as (
          select * from waiting where place <= %(per_tenant)s
          order by next_attempt_at limit %(free)s
        ), taken as (
          select d.tenant_id, d.id, due.url from due
          join webhook_deliveries d on d.tenant_id = due.tenant_id and d.id = due.id
          where d.next_attempt_at <= statement_timestamp()
          for update of d skip locked
        )
        update webhook_deliveries d
        set attempts = attempts + 1, claimed_until = statement_timestamp() + %(lease)s
        from taken
        where d.tenant_id = taken.tenant_id and d.id = taken.id
        returning d.tenant_id, d.id, d.endpoint_id, taken.url, d.message_id, d.body, d.attempts
        """,
        {
            "per_endpoint": PER_ENDPOINT,
            "per_tenant": PER_TENANT,
            "free": free,
            "lease": LEASE,
        },
        prepare=False,  # a plan for any limit is a bad plan for these
    ).fetchall()
    return [Delivery(*row) for row in rows]


def _give_up_leftovers(conn: Connection[Any]) -> None:
    """Give up what waits for an endpoint that's off. The database trigger does this too, but it can't
    see a transaction that's still open. A lock would close that gap, and then a customer who sends
    events all the time could never switch the endpoint off.
    """
    conn.execute(
        "with leftover as (select d.tenant_id, d.id from webhook_deliveries d"
        " join webhook_endpoints e on e.tenant_id = d.tenant_id and e.id = d.endpoint_id"
        " where e.disabled_at is not null and d.next_attempt_at is not null"
        " for update of d skip locked)"
        " update webhook_deliveries d"
        " set next_attempt_at = null, last_error = 'The endpoint was switched off'"
        " from leftover l where d.tenant_id = l.tenant_id and d.id = l.id"
    )


def _record(conn: Connection[Any], delivery: Delivery, outcome: Outcome) -> None:
    """Save how it went, unless another worker has taken over this delivery since."""
    last = delivery.attempt > len(WAITS)
    pause = None
    if not outcome.ok and not last:
        planned = WAITS[delivery.attempt - 1] * secrets.SystemRandom().uniform(1, 1.2)
        pause = max(planned, outcome.retry_after)
    # Two transactions: switching an endpoint off changes the rows of its other deliveries too, and
    # their workers would wait for this row while we wait for theirs.
    with conn.transaction():
        saved = conn.execute(
            "update webhook_deliveries d set last_status = %s, last_error = %s, claimed_until = null,"
            " delivered_at = case when %s then now() end, next_attempt_at = ("
            "   select now() + %s::interval from webhook_endpoints e"
            "   where e.tenant_id = d.tenant_id and e.id = d.endpoint_id and e.disabled_at is null)"
            " where tenant_id = %s and id = %s and attempts = %s"
            " returning created_at",
            (
                outcome.status,
                outcome.error,
                outcome.ok,
                pause,
                delivery.tenant_id,
                delivery.id,
                delivery.attempt,
            ),
        ).fetchone()
    if not saved or outcome.ok or not (last or outcome.status == 410):
        return
    # Switch the endpoint off if it asked for that, or if nothing has got through since this event.
    off = conn.execute(
        "update webhook_endpoints e set disabled_at = now(), disabled_reason = %s"
        " where e.tenant_id = %s and e.id = %s and e.disabled_at is null"
        " and (%s or not exists (select from webhook_deliveries d"
        "   where d.tenant_id = e.tenant_id and d.endpoint_id = e.id and d.delivered_at > %s))",
        (
            "gone" if outcome.status == 410 else "failing",
            delivery.tenant_id,
            delivery.endpoint_id,
            outcome.status == 410,
            saved[0],
        ),
    ).rowcount
    # ADAPT: tell the customer by email. They can't see that they're missing events.
    logger.error(
        "Webhook %s given up%s, endpoint %s",
        delivery.message_id,
        " and endpoint switched off" if off else "",
        delivery.endpoint_id,
    )


@dataclass(frozen=True)
class Worker:
    """Sends what's due. Start as many as you need, in processes of their own.

    `keys_of(tenant_id, endpoint_id)` returns the endpoint's signing secrets, newest first.
    """

    pool: ConnectionPool
    keys_of: Callable[[UUID, UUID], Sequence[str]]
    sender: Sender = field(default_factory=Sender)

    def attempt(self, delivery: Delivery) -> None:
        """Make one attempt and save how it went. Whatever goes wrong, the attempts come to an end."""
        try:
            if delivery.attempt > len(WAITS) + 1:
                raise RuntimeError("The last attempt ended without a result")
            keys = self.keys_of(delivery.tenant_id, delivery.endpoint_id)
            outcome = self.sender.send(delivery, keys)
        except Exception:
            logger.exception("Webhook %s couldn't be sent", delivery.message_id)
            outcome = Outcome(error="We couldn't send this")
        try:
            with self.pool.connection() as conn:
                _record(conn, delivery, outcome)
        except Exception:  # it's due again after the lease
            logger.exception("Webhook %s couldn't be saved", delivery.message_id)

    def run(self, stop: threading.Event, idle: float = 1.0) -> None:
        """Work until `stop` is set, for example by SIGTERM. Then finish the attempts under way.

        Each thread that comes free takes the next delivery. Nothing waits for the slowest one.
        Finishing takes up to TIME_LIMIT. If the platform ends the process sooner, those events may go
        out twice.
        """
        running: set[Future[None]] = set()
        sweep_at = 0.0
        with ThreadPoolExecutor(THREADS) as threads:
            while not stop.is_set():
                if time.monotonic() >= sweep_at:
                    sweep_at = time.monotonic() + SWEEP
                    try:  # on its own: sending goes on if this fails
                        with self.pool.connection() as conn:
                            _give_up_leftovers(conn)
                    except Exception:
                        logger.exception(
                            "Can't give up what waits for endpoints that are off"
                        )
                claimed: list[Delivery] = []
                try:
                    with self.pool.connection() as conn:
                        claimed = _claim(conn, THREADS - len(running))
                except Exception:
                    logger.exception("Can't read the due webhooks")
                running |= {threads.submit(self.attempt, d) for d in claimed}
                if running:
                    running = wait(running, idle, FIRST_COMPLETED).not_done
                else:
                    stop.wait(idle)
