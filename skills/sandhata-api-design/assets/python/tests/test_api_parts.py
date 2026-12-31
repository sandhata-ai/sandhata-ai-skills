"""Tests for the API templates, on a real Postgres and a local HTTPS server.

    pip install pytest httpx trustme
    API_TEST_DATABASE_URL=postgresql://postgres:<password>@127.0.0.1:5432/postgres pytest

It creates a database of its own on that server and drops it again. ADAPT: the import of `app`.
"""

import json
import os
import socket
import ssl
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import UUID, uuid4

import httpcore
import psycopg
import pytest
import trustme
from app import idempotency, pages, problems, webhooks_in, webhooks_out
from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg_pool import ConnectionPool
from pydantic import BaseModel
from standardwebhooks import Webhook
from starlette.testclient import WebSocketDenialResponse

SQL = Path(__file__).parent / "api.sql"  # ADAPT: or run your migrations
SECRET = "whsec_" + "c2VjcmV0LWZvci10ZXN0cy1vbmx5LTEyMzQ1Njc4"
OLD_SECRET = "whsec_" + "b2xkLXNlY3JldC1mb3ItdGVzdHMtMTIzNDU2Nzg5"
TENANT, OTHER = uuid4(), uuid4()


@pytest.fixture(scope="session")
def database() -> Iterator[str]:
    server = os.environ["API_TEST_DATABASE_URL"]
    if conninfo_to_dict(server).get("host") not in {"127.0.0.1", "localhost"}:
        pytest.exit("These tests only run against a local database", 2)
    name = f"api_test_{uuid4().hex}"
    with psycopg.connect(server, autocommit=True) as conn:
        for role in ("app", "worker", "cleanup"):
            if not conn.execute(
                "select 1 from pg_roles where rolname = %s", (role,)
            ).fetchone():
                conn.execute(f"create role {role}")
        conn.execute("grant app to worker")
        conn.execute(f"create database {name}")
        url = make_conninfo(server, dbname=name)
        with psycopg.connect(url) as setup:
            setup.execute(SQL.read_text())
            setup.execute("create table refunds (tenant_id uuid, amount integer)")
            setup.execute("alter table refunds enable row level security")
            setup.execute(
                "create policy tenant on refunds to app"
                " using (tenant_id = (select current_tenant()))"
            )
            setup.execute("grant select, insert on refunds to app")
        yield url
        conn.execute(f"drop database {name} with (force)")


def pool_as(url: str, role: str) -> ConnectionPool:
    return ConnectionPool(
        make_conninfo(url, options=f"-c role={role}"), max_size=12, open=True
    )


@pytest.fixture
def app_pool(database: str) -> Iterator[ConnectionPool]:
    with psycopg.connect(database) as conn:
        conn.execute(
            "truncate idempotency_keys, webhook_endpoints, webhook_inbox, refunds cascade"
        )
    with pool_as(database, "app") as pool:
        yield pool


@pytest.fixture
def worker_pool(database: str, app_pool: ConnectionPool) -> Iterator[ConnectionPool]:
    with pool_as(database, "worker") as pool:
        yield pool


def as_tenant(conn: psycopg.Connection, tenant: UUID = TENANT) -> None:
    conn.execute("select set_config('app.tenant_id', %s, true)", (str(tenant),))


def one(pool: ConnectionPool, query: str) -> tuple:
    with pool.connection() as conn:
        as_tenant(conn)
        return conn.execute(query).fetchone()


# Errors ------------------------------------------------------------------------------------------


class SignIn(BaseModel):
    password: int


def error_app() -> TestClient:
    app = FastAPI(responses=problems.PROBLEM_RESPONSES)

    @app.post("/sign-in")
    def sign_in(body: SignIn) -> None: ...

    @app.get("/keyed")
    def keyed(key: idempotency.IdempotencyKey) -> str:
        return key

    @app.get("/crash")
    def crash() -> None:
        raise RuntimeError("password=hunter2")

    @app.get("/refused")
    def refused() -> None:
        raise HTTPException(403, "Your role doesn't allow this.", {"X-Reason": "role"})

    @app.get("/own")
    def own() -> None:
        raise problems.ProblemError(HTTPStatus.CONFLICT, "already-refunded", "Refunded")

    @app.get("/teapot")
    def teapot() -> None:
        raise HTTPException(499, "Closed")

    @app.get("/broken-stream")
    def broken_stream() -> StreamingResponse:
        def parts() -> Iterator[bytes]:
            yield b"half"
            raise RuntimeError

        return StreamingResponse(parts())

    def nobody() -> None:
        raise HTTPException(401, "Sign in to continue.")

    @app.websocket("/private", dependencies=[Depends(nobody)])
    async def private(socket: WebSocket) -> None: ...

    @app.websocket("/broken")
    async def broken(socket: WebSocket) -> None:
        raise RuntimeError

    @app.websocket("/socket")
    async def ws(socket: WebSocket) -> None:
        await socket.accept()
        await socket.close()

    @app.middleware("http")
    async def busy(request: Request, call_next: Callable) -> Response:
        if "busy" in request.headers:
            raise problems.ProblemError(
                HTTPStatus.TOO_MANY_REQUESTS,
                "busy",
                "Busy",
                headers={"Retry-After": "9"},
            )
        return await call_next(request)

    problems.install(app)
    app.add_middleware(CORSMiddleware, allow_origins=["https://ours.example"])
    return TestClient(app)


@pytest.mark.parametrize(
    ("method", "path", "status"),
    [
        ("GET", "/crash", 500),
        ("GET", "/refused", 403),
        ("GET", "/own", 409),
        ("GET", "/teapot", 499),
        ("GET", "/nothing-here", 404),
        ("DELETE", "/own", 405),
        ("POST", "/sign-in", 422),
        ("GET", "/keyed", 400),
    ],
)
def test_every_error_has_one_shape(method: str, path: str, status: int) -> None:
    answer = error_app().request(method, path)
    assert answer.status_code == status
    assert answer.headers["content-type"] == "application/problem+json"
    body = answer.json()
    assert body["status"] == status
    assert body["type"] and body["title"]
    assert body["request_id"] == answer.headers["x-request-id"]
    assert answer.headers.get_list("x-request-id") == [body["request_id"]]


def test_errors_give_nothing_away() -> None:
    client = error_app()
    assert "hunter2" not in client.get("/crash").text
    answer = client.post("/sign-in", json={"password": "hunter2"})
    assert "hunter2" not in answer.text
    assert answer.json()["errors"][0]["field"] == "password"


def test_errors_keep_their_headers_and_type() -> None:
    with error_app() as client:  # also runs startup and shutdown
        assert client.get("/own").status_code == 409
    assert client.get("/refused").headers["x-reason"] == "role"
    assert client.get("/own").json()["type"].endswith("/already-refunded")


def test_a_browser_app_can_read_each_error() -> None:
    for path, headers in (("/crash", {}), ("/own", {}), ("/own", {"busy": "1"})):
        origin = {"Origin": "https://ours.example"}
        answer = error_app().get(path, headers=headers | origin)
        assert answer.headers["content-type"] == "application/problem+json"
        assert answer.headers["access-control-allow-origin"] == "https://ours.example"


def test_middleware_can_refuse_a_request() -> None:
    answer = error_app().get("/own", headers={"busy": "1"})
    assert answer.status_code == 429
    assert answer.headers["retry-after"] == "9"
    assert answer.json()["type"].endswith("/busy")


def test_what_cannot_be_answered_any_more_is_passed_on() -> None:
    with pytest.raises(RuntimeError):
        error_app().get("/broken-stream")
    with pytest.raises(RuntimeError), error_app().websocket_connect("/broken"):
        pass


def test_a_refused_socket_gets_the_same_answer() -> None:
    with (
        pytest.raises(WebSocketDenialResponse) as caught,
        error_app().websocket_connect("/private"),
    ):
        pass
    assert caught.value.status_code == 401
    assert caught.value.json()["request_id"] == caught.value.headers["x-request-id"]


def test_sockets_still_work() -> None:
    with error_app().websocket_connect("/socket") as ws:
        assert ws.receive()["type"] == "websocket.close"


def test_the_schema_documents_the_errors_that_are_sent() -> None:
    answers = (
        error_app()
        .get("/openapi.json")
        .json()["paths"]["/sign-in"]["post"]["responses"]
    )
    assert set(answers) == {"200", "4XX", "5XX"}
    assert "application/problem+json" in answers["4XX"]["content"]


# Repeats -----------------------------------------------------------------------------------------


def refund(
    pool: ConnectionPool,
    key: str = "k1",
    amount: int = 5,
    tenant: UUID = TENANT,
    caller: str = "ann",
    fail: bool = False,
    status: int = 201,
) -> idempotency.Reply:
    request = idempotency.KeyedRequest(
        tenant, caller, "refunds.create", key, b"%d" % amount
    )
    with pool.connection() as conn:
        as_tenant(conn, tenant)

        def work() -> idempotency.Reply:
            conn.execute("insert into refunds values (%s, %s)", (tenant, amount))
            if fail:
                raise RuntimeError
            return idempotency.Reply(status, json.dumps({"n": str(uuid4())}).encode())

        return idempotency.run_once(conn, request, work)


def refunds(pool: ConnectionPool) -> int:
    return one(pool, "select count(*) from refunds")[0]


def test_a_repeat_gets_the_first_answer_and_does_nothing(
    app_pool: ConnectionPool,
) -> None:
    first, second = refund(app_pool), refund(app_pool)
    assert (second.status, second.body) == (first.status, first.body)
    assert (first.repeated, second.repeated) == (False, True)
    assert second.response().headers["idempotency-replayed"] == "true"
    assert "idempotency-replayed" not in first.response().headers
    assert refunds(app_pool) == 1


def test_a_key_belongs_to_one_caller_in_one_tenant(app_pool: ConnectionPool) -> None:
    replies = [
        refund(app_pool),
        refund(app_pool, caller="ben"),
        refund(app_pool, tenant=OTHER),
        refund(app_pool, key="k2"),
    ]
    assert len({r.body for r in replies}) == 4
    assert not any(r.repeated for r in replies)
    assert refunds(app_pool) == 3  # and one that this tenant can't see


def test_a_key_cannot_be_used_for_something_else(app_pool: ConnectionPool) -> None:
    refund(app_pool)
    with pytest.raises(problems.ProblemError) as caught:
        refund(app_pool, amount=6)
    assert caught.value.status == 422
    assert refunds(app_pool) == 1


@pytest.mark.parametrize("bad", [{"fail": True}, {"status": 409}])
def test_after_a_failure_the_same_key_works_again(
    app_pool: ConnectionPool, bad: dict
) -> None:
    with pytest.raises((RuntimeError, ValueError)):
        refund(app_pool, **bad)
    assert refunds(app_pool) == 0
    assert not refund(app_pool).repeated
    assert refunds(app_pool) == 1


class RefundIn(BaseModel):
    amount: int


class NewRefundIn(RefundIn):
    memo: str | None = None


class Refund(BaseModel):
    n: str


def refund_app(pool: ConnectionPool, model: type[RefundIn]) -> TestClient:
    """The example from idempotency.py, as a whole."""
    app = FastAPI(responses=problems.PROBLEM_RESPONSES)

    @app.post("/v1/refunds", status_code=201, response_model=Refund)
    def create(body: model, key: idempotency.IdempotencyKey) -> Response:
        content = body.model_dump_json(exclude_unset=True).encode()
        request = idempotency.KeyedRequest(
            TENANT, "ann", "refunds.create", key, content
        )
        with pool.connection() as conn:
            as_tenant(conn)

            def work() -> idempotency.Reply:
                conn.execute("insert into refunds values (%s, 1)", (TENANT,))
                number = str(uuid4())
                return idempotency.Reply(
                    201, b'{"n": "%s"}' % number.encode(), f"/v1/refunds/{number}"
                )

            reply = idempotency.run_once(conn, request, work)
        return reply.response()

    problems.install(app)
    return TestClient(app)


def test_a_repeat_over_http_also_after_a_deploy_with_a_new_field(
    app_pool: ConnectionPool,
) -> None:
    sent = {"json": {"amount": 5}, "headers": {"Idempotency-Key": "k1"}}
    first = refund_app(app_pool, RefundIn).post("/v1/refunds", **sent)
    second = refund_app(app_pool, NewRefundIn).post("/v1/refunds", **sent)
    assert (first.status_code, second.status_code) == (201, 201)
    assert first.json() == second.json()
    assert first.headers["location"] == second.headers["location"]
    assert refunds(app_pool) == 1


def test_the_answer_stays_in_the_contract(app_pool: ConnectionPool) -> None:
    contract = refund_app(app_pool, RefundIn).get("/openapi.json").json()
    answers = contract["paths"]["/v1/refunds"]["post"]["responses"]
    schema = answers["201"]["content"]["application/json"]["schema"]
    assert schema["$ref"].endswith("/Refund")


def test_it_refuses_to_run_without_a_transaction(database: str) -> None:
    request = idempotency.KeyedRequest(TENANT, "ann", "refunds.create", "k1", b"5")
    with (
        psycopg.connect(database, autocommit=True) as conn,
        pytest.raises(RuntimeError, match="inside a transaction"),
    ):
        idempotency.run_once(conn, request, lambda: idempotency.Reply(200, b""))


def test_twenty_at_once_take_effect_once(app_pool: ConnectionPool) -> None:
    results: list[str] = []

    def call() -> None:
        try:
            refund(app_pool)
            results.append("ok")
        except problems.ProblemError as exc:
            results.append(exc.code)

    threads = [threading.Thread(target=call) for _ in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(results) == 20
    assert set(results) <= {"ok", "request-in-progress"}
    assert refunds(app_pool) == 1


def test_a_repeat_while_the_first_runs_is_told_to_wait(
    app_pool: ConnectionPool,
) -> None:
    request = idempotency.KeyedRequest(TENANT, "ann", "refunds.create", "k1", b"5")
    with app_pool.connection() as conn:
        conn.execute("select pg_advisory_xact_lock(%s)", (request.lock_number(),))
        with pytest.raises(problems.ProblemError) as caught:
            refund(app_pool)
    assert caught.value.status == 409
    assert caught.value.headers


def test_provider_keys_differ_by_caller_and_parts_cannot_run_together() -> None:
    def key(tenant: UUID, caller: str, operation: str, key: str) -> str:
        return idempotency.KeyedRequest(
            tenant, caller, operation, key, b""
        ).provider_key()

    assert key(TENANT, "a", "o", "k") == key(TENANT, "a", "o", "k")
    assert key(TENANT, "a", "o", "k") != key(OTHER, "a", "o", "k")
    assert key(TENANT, "ab", "c", "k") != key(TENANT, "a", "bc", "k")


@pytest.mark.parametrize(
    ("sent", "status"),
    [
        ('"abc"', 200),
        ("abc", 200),
        ("", 400),
        ('"', 400),
        ("a b", 400),
        ("a" * 256, 400),
    ],
)
def test_the_key_header(sent: str, status: int) -> None:
    answer = error_app().get("/keyed", headers={"Idempotency-Key": sent})
    assert answer.status_code == status
    if status == 200:
        assert answer.json() == "abc"


# Pages -------------------------------------------------------------------------------------------


def test_a_cursor_comes_back_exactly() -> None:
    cursor = pages.Cursor(datetime(2026, 1, 2, 3, 4, 5, 678901, UTC), uuid4())
    text = cursor.text("invoices", {"status": "open"})
    assert pages.Cursor.read(text, "invoices", {"status": "open"}) == cursor


@pytest.mark.parametrize(
    "text",
    [
        "",
        "x",
        "é",
        "bnVsbA",
        "W10",
        "WzEsMiwzXQ",
        pages.Cursor(datetime(2026, 1, 2, tzinfo=UTC), uuid4()).text(
            "invoices", {"a": "b"}
        ),
        pages.Cursor(datetime(2026, 1, 2, tzinfo=UTC), uuid4()).text("customers", {}),
        pages.Cursor(datetime(2026, 1, 2), uuid4()).text("invoices", {}),
    ],
)
def test_a_broken_cursor_is_a_400(text: str) -> None:
    with pytest.raises(problems.ProblemError) as caught:
        pages.Cursor.read(text, "invoices", {})
    assert caught.value.status == 400


# Webhooks that come in ---------------------------------------------------------------------------


@pytest.fixture
def receiver(app_pool: ConnectionPool) -> TestClient:
    app = FastAPI()
    problems.install(app)
    app.include_router(webhooks_in.router)
    app.state.pool = app_pool
    app.state.webhook_secrets = {"payments": [SECRET, OLD_SECRET]}
    return TestClient(app)


def signed(
    body: bytes, event: str = "evt_1", secret: str = SECRET, age: int = 0
) -> dict:
    when = datetime.now(UTC) - timedelta(seconds=age)
    return {
        "webhook-id": event,
        "webhook-timestamp": str(int(when.timestamp())),
        "webhook-signature": Webhook(secret).sign(event, when, body),
    }


def events(worker_pool: ConnectionPool) -> int:
    return one(worker_pool, "select count(*) from webhook_inbox")[0]


def test_a_signed_event_is_stored_once(
    receiver: TestClient, worker_pool: ConnectionPool
) -> None:
    body = b'{ "type": "paid" }'
    for secret in (SECRET, OLD_SECRET, SECRET):
        answer = receiver.post(
            "/webhooks/payments", content=body, headers=signed(body, secret=secret)
        )
        assert answer.status_code == 202
    assert events(worker_pool) == 1
    stored = one(worker_pool, "select body from webhook_inbox")[0]
    assert bytes(stored) == body


@pytest.mark.parametrize(
    ("path", "headers"),
    [
        ("payments", {}),
        ("payments", signed(b"other body")),
        (
            "payments",
            signed(b"{}", secret="whsec_" + "eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4"),
        ),
        ("payments", signed(b"{}", age=600)),
        ("payments", signed(b"{}", age=-600)),
        ("payments", signed(b"{}") | {"webhook-id": "evt_2"}),
        ("unknown", signed(b"{}")),
    ],
)
def test_a_wrong_signature_stores_nothing(
    receiver: TestClient, worker_pool: ConnectionPool, path: str, headers: dict
) -> None:
    answer = receiver.post(f"/webhooks/{path}", content=b"{}", headers=headers)
    assert answer.status_code == 401
    assert events(worker_pool) == 0


def test_a_huge_event_is_refused(receiver: TestClient) -> None:
    body = b"x" * (webhooks_in.MAX_BODY + 1)
    answer = receiver.post("/webhooks/payments", content=body, headers=signed(body))
    assert answer.status_code == 413


def arrive(receiver: TestClient, event: str = "evt_1", body: bytes = b"{}") -> None:
    receiver.post("/webhooks/payments", content=body, headers=signed(body, event))


def due_again(pool: ConnectionPool) -> None:
    with pool.connection() as conn:
        conn.execute(
            "update webhook_inbox set next_attempt_at = now() - interval '1 minute'"
            " where next_attempt_at is not null"
        )


def add_refund(conn: psycopg.Connection) -> None:
    as_tenant(conn)
    conn.execute("insert into refunds values (%s, 1)", (TENANT,))


def add_and_fail(conn: psycopg.Connection) -> None:
    add_refund(conn)
    raise RuntimeError("card 4242")


def test_an_event_is_processed_once_and_retried_after_a_failure(
    receiver: TestClient, worker_pool: ConnectionPool
) -> None:
    arrive(receiver)
    assert webhooks_in.process_next(worker_pool, lambda *_: add_and_fail)
    assert not webhooks_in.process_next(worker_pool, lambda *_: add_refund)  # it waits
    due_again(worker_pool)
    assert webhooks_in.process_next(worker_pool, lambda *_: add_refund)
    assert not webhooks_in.process_next(worker_pool, lambda *_: add_refund)
    row = one(
        worker_pool, "select attempts, last_error, processed_at from webhook_inbox"
    )
    assert row[:2] == (2, None) and row[2]
    assert refunds(worker_pool) == 1


def lose_the_connection(conn: psycopg.Connection) -> None:
    add_refund(conn)
    conn.close()


@pytest.mark.parametrize("change", [add_and_fail, lose_the_connection])
def test_a_bad_event_is_given_up_and_does_not_block_the_next(
    receiver: TestClient, worker_pool: ConnectionPool, change: webhooks_in.Change
) -> None:
    arrive(receiver, "evt_bad", b'"bad"')
    done: list[bytes] = []

    def handle(_: str, body: bytes) -> webhooks_in.Change:
        done.append(body)
        return change if body == b'"bad"' else add_refund

    webhooks_in.process_next(worker_pool, handle)
    arrive(receiver, "evt_good")
    webhooks_in.process_next(worker_pool, handle)
    assert done == [b'"bad"', b"{}"]
    for _ in range(webhooks_in.MAX_ATTEMPTS + 2):
        due_again(worker_pool)
        webhooks_in.process_next(worker_pool, handle)
    assert done.count(b'"bad"') == webhooks_in.MAX_ATTEMPTS
    query = (
        "select processed_at, next_attempt_at from webhook_inbox where body = '\"bad\"'"
    )
    assert one(worker_pool, query) == (None, None)
    assert refunds(worker_pool) == 1


def test_an_event_that_kills_its_worker_is_given_up(
    receiver: TestClient, worker_pool: ConnectionPool
) -> None:
    arrive(receiver)

    def killed(*_: object) -> webhooks_in.Change:
        raise SystemExit  # nothing is saved, as after a crash

    for _ in range(webhooks_in.MAX_ATTEMPTS):
        with pytest.raises(SystemExit):
            webhooks_in.process_next(worker_pool, killed)
        due_again(worker_pool)
    assert webhooks_in.process_next(worker_pool, killed)
    due_again(worker_pool)
    assert not webhooks_in.process_next(worker_pool, killed)


def test_two_workers_on_one_event_change_things_once(
    receiver: TestClient, worker_pool: ConnectionPool
) -> None:
    arrive(receiver)

    def slow(*_: object) -> webhooks_in.Change:
        due_again(worker_pool)  # the lease has run out, and another worker takes it
        assert webhooks_in.process_next(worker_pool, lambda *_: add_refund)
        return add_refund

    assert webhooks_in.process_next(worker_pool, slow)
    assert refunds(worker_pool) == 1
    assert one(worker_pool, "select processed_at from webhook_inbox")[0]


def test_a_lost_answer_to_the_commit_repeats_nothing(
    receiver: TestClient, worker_pool: ConnectionPool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The database commits, and the connection breaks before we hear of it."""
    arrive(receiver)
    real, calls = worker_pool.connection, iter(range(9))

    @contextmanager
    def connection() -> Iterator[psycopg.Connection]:
        with real() as conn:
            yield conn
        if next(calls) == 1:  # the second transaction is the one with the change
            raise psycopg.OperationalError

    with monkeypatch.context() as patch:
        patch.setattr(worker_pool, "connection", connection)
        assert webhooks_in.process_next(worker_pool, lambda *_: add_refund)
    due_again(worker_pool)
    assert not webhooks_in.process_next(worker_pool, lambda *_: add_refund)
    assert refunds(worker_pool) == 1
    row = one(
        worker_pool, "select processed_at is null, next_attempt_at from webhook_inbox"
    )
    assert row == (False, None)


def test_a_handler_can_send_a_webhook_of_its_own(
    receiver: TestClient,
    app_pool: ConnectionPool,
    worker_pool: ConnectionPool,
    customer: "Customer",
) -> None:
    endpoint(app_pool, customer.url)
    arrive(receiver)

    def tell(conn: psycopg.Connection) -> None:
        add_refund(conn)
        webhooks_out.enqueue(conn, TENANT, "invoice.paid", {})

    webhooks_in.process_next(worker_pool, lambda *_: tell)
    assert deliver(worker_pool, customer.sender()) == 1


# Webhooks that go out ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("93.184.215.14", True),
        ("2606:4700:4700::1111", True),
        ("64:ff9b::5db8:d70e", True),
        ("127.0.0.1", False),
        ("10.0.0.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("0.0.0.0", False),  # noqa: S104
        ("224.0.0.1", False),
        ("::1", False),
        ("fe80::1%en0", False),
        ("fd00::1", False),
        ("::ffff:10.0.0.1", False),
        ("64:ff9b::a00:1", False),
        ("2002:a00:1::", False),
        ("::10.0.0.1", False),
        ("::ffff:0:10.0.0.1", False),
        ("fec0::1", False),
    ],
)
def test_only_public_addresses(address: str, public: bool) -> None:
    assert webhooks_out.is_public(address) is public


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/hook",
        "ftp://example.com",
        "https://",
        "https://user:pw@example.com",
        "https://@example.com",
        "https://example.com:8443",
        "https://example.com:port",
        "https://example.com:0",
        "HTTPS://example.com",
        "https://exämple.com",
        "https://example.com/a b",
        "https://example.com\\@internal",
        "https://[bad",
    ],
)
def test_bad_urls_are_refused(url: str) -> None:
    with pytest.raises(webhooks_out.BlockedAddressError):
        webhooks_out.check_url(url)


class Customer:
    """A customer's HTTPS server. `status` says how it answers."""

    def __init__(self) -> None:
        self.status = 200
        self.headers: dict[str, str] = {}
        self.got: list[tuple[dict, bytes]] = []
        ca = trustme.CA()
        server_side = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ca.issue_cert("localhost").configure_cert(server_side)
        self.trust = ssl.create_default_context()
        ca.configure_trust(self.trust)
        customer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                size = int(self.headers["content-length"])
                headers = {k.lower(): v for k, v in self.headers.items()}
                customer.got.append((headers, self.rfile.read(size)))
                if customer.status == 0:  # one byte now and then, for ever
                    try:
                        while True:
                            self.wfile.write(b"H")
                            time.sleep(0.2)
                    except OSError:
                        return
                if customer.status == 1:
                    self.wfile.write(b"not http\r\n\r\n")
                    return
                self.send_response(customer.status)
                for name, value in customer.headers.items():
                    self.send_header(name, value)
                self.send_header("content-length", "1000000")  # never sent
                self.end_headers()

            def log_message(self, *_: object) -> None: ...

        class Server(ThreadingHTTPServer):
            request_queue_size = 128
            daemon_threads = True

        self.server = Server(("127.0.0.1", 0), Handler)
        self.server.socket = server_side.wrap_socket(
            self.server.socket, server_side=True
        )
        self.port = self.server.server_address[1]
        self.url = f"https://localhost:{self.port}/hook"
        threading.Thread(
            target=self.server.serve_forever, args=(0.02,), daemon=True
        ).start()

    def sender(self, **changes: object) -> webhooks_out.Sender:
        settings = {
            "allowed": lambda _: True,
            "ports": (self.port,),
            "ssl_context": self.trust,
            "time_limit": 5.0,
        }
        return webhooks_out.Sender(**(settings | changes))


@pytest.fixture
def customer() -> Iterator[Customer]:
    server = Customer()
    yield server
    server.server.shutdown()
    server.server.server_close()


def endpoint(pool: ConnectionPool, url: str, tenant: UUID = TENANT) -> UUID:
    with pool.connection() as conn:
        as_tenant(conn, tenant)
        return conn.execute(
            "insert into webhook_endpoints (url, event_types)"
            " values (%s, '{invoice.paid}') returning id",
            (url,),
        ).fetchone()[0]


def pay(pool: ConnectionPool, event: str = "invoice.paid") -> str:
    with pool.connection() as conn:
        as_tenant(conn)
        return webhooks_out.enqueue(conn, TENANT, event, {"id": "inv_1"})


def both_keys(*_: UUID) -> list[str]:
    return [SECRET, OLD_SECRET]


def deliver(
    pool: ConnectionPool, sender: webhooks_out.Sender, keys_of: Callable = both_keys
) -> int:
    """One round, to the end. The real worker is `Worker.run`."""
    worker = webhooks_out.Worker(pool, keys_of, sender)
    with pool.connection() as conn:
        claimed = webhooks_out._claim(conn, webhooks_out.THREADS)
    with ThreadPoolExecutor(10) as threads:
        list(threads.map(worker.attempt, claimed))
    return len(claimed)


def last(pool: ConnectionPool, columns: str) -> tuple:
    return one(
        pool,
        f"select {columns} from webhook_deliveries"  # noqa: S608 - our own text
        " order by created_at desc limit 1",
    )


def due_now(pool: ConnectionPool) -> None:
    with pool.connection() as conn:
        conn.execute(
            "update webhook_deliveries set next_attempt_at = now()"
            " where next_attempt_at is not null"
        )


def test_an_event_goes_to_the_right_endpoints_signed(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url)
    endpoint(app_pool, customer.url, OTHER)
    message_id = pay(app_pool)
    pay(app_pool, "invoice.created")
    assert deliver(worker_pool, customer.sender()) == 1
    assert deliver(worker_pool, customer.sender()) == 0
    [(headers, body)] = customer.got
    assert headers["webhook-id"] == message_id
    for secret in (SECRET, OLD_SECRET):
        event = Webhook(secret).verify(body, headers)
        assert event["type"] == "invoice.paid"
    assert last(worker_pool, "last_status, delivered_at is not null") == (200, True)


def test_a_login_that_sees_all_tenants_still_reports_to_one(
    database: str, app_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url)
    endpoint(app_pool, customer.url, OTHER)
    with psycopg.connect(database) as conn:
        webhooks_out.enqueue(conn, TENANT, "invoice.paid", {})
        rows = conn.execute("select tenant_id from webhook_deliveries").fetchall()
    assert rows == [(TENANT,)]


def test_nothing_is_sent_if_the_change_is_rolled_back(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url)
    with pytest.raises(RuntimeError), app_pool.connection() as conn:
        as_tenant(conn)
        webhooks_out.enqueue(conn, TENANT, "invoice.paid", {})
        raise RuntimeError
    assert deliver(worker_pool, customer.sender()) == 0


@pytest.mark.parametrize("status", [302, 404, 500, 503, 1])
def test_a_failure_is_repeated_with_the_same_id(
    app_pool: ConnectionPool,
    worker_pool: ConnectionPool,
    customer: Customer,
    status: int,
) -> None:
    endpoint(app_pool, customer.url)
    pay(app_pool)
    customer.status = status
    customer.headers = {"Location": "https://localhost/elsewhere"}
    deliver(worker_pool, customer.sender())
    assert deliver(worker_pool, customer.sender()) == 0  # it waits first
    due_now(worker_pool)
    customer.status = 204
    assert deliver(worker_pool, customer.sender()) == 1
    assert len({headers["webhook-id"] for headers, _ in customer.got}) == 1
    assert last(worker_pool, "attempts, last_status") == (2, 204)


@pytest.mark.parametrize(
    ("value", "low", "high"),
    [
        ("3600", 3595, 3605),
        ("99999999999999999999", 86395, 86405),
        ("-5", 0, 10),
        ("soon", 0, 10),
        ("Fri, 01 Jan 2100 00:00:00 GMT", 86395, 86405),
        ("Fri, 01 Jan 2100 00:00:00 -0000", 0, 10),
        ("Fri, 01 Jan 2100 00:00:00 +99999999999999999999", 0, 10),
    ],
)
def test_retry_after_is_respected_up_to_a_day(
    app_pool: ConnectionPool,
    worker_pool: ConnectionPool,
    customer: Customer,
    value: str,
    low: int,
    high: int,
) -> None:
    endpoint(app_pool, customer.url)
    pay(app_pool)
    customer.status, customer.headers = 503, {"Retry-After": value}
    deliver(worker_pool, customer.sender())
    wait = last(worker_pool, "extract(epoch from next_attempt_at - now())")[0]
    assert low <= wait <= high
    assert last(worker_pool, "last_status") == (503,)


def test_a_slow_answer_ends_at_the_time_limit(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url)
    pay(app_pool)
    customer.status = 0
    start = time.monotonic()
    deliver(worker_pool, customer.sender(time_limit=1.0))
    assert time.monotonic() - start < 3
    assert last(worker_pool, "last_error")[0] == "No answer within the time limit"


def test_a_name_that_points_inside_is_never_connected_to(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url)
    pay(app_pool)
    deliver(worker_pool, customer.sender(allowed=webhooks_out.is_public))
    assert customer.got == []
    assert "private address" in last(worker_pool, "last_error")[0]


def test_the_checked_address_is_the_one_that_is_used(
    customer: Customer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The name gives a good address first, and a private one to anyone who asks again."""
    answers = iter(["93.184.215.14", "127.0.0.1"])
    connected: list[str] = []

    def lookup(*_: object, **__: object) -> list:
        return [(0, 0, 0, "", (next(answers), 443))]

    def connect(self: object, host: str, *_: object, **__: object) -> None:
        connected.append(host)
        raise httpcore.ConnectError

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", connect)
    delivery = webhooks_out.Delivery(
        TENANT, uuid4(), uuid4(), "https://customer.example/hook", "msg_1", "{}", 1
    )
    outcome = webhooks_out.Sender().send(delivery, [SECRET])
    assert outcome.error == "The connection failed"
    assert connected == ["93.184.215.14"]


def test_a_connection_stops_at_its_end_time() -> None:
    stream = webhooks_out._TimedStream(httpcore.NetworkStream(), time.monotonic())
    with pytest.raises(httpcore.TimeoutException):
        stream.read(1)


def test_no_time_left_means_no_connection(customer: Customer) -> None:
    delivery = webhooks_out.Delivery(
        TENANT, uuid4(), uuid4(), customer.url, "m", "{}", 1
    )
    assert customer.sender(time_limit=0.0).send(delivery, [SECRET]).error
    assert customer.got == []


def test_it_tries_the_next_address_only_while_there_is_time(
    customer: Customer, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = [(0, 0, 0, "", (ip, 443)) for ip in ("93.184.215.14", "93.184.215.15")]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: found)
    tried: list[str] = []

    def connect(self: object, host: str, *_: object, **__: object) -> None:
        tried.append(host)
        time.sleep(0.2)
        raise httpcore.ConnectTimeout

    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", connect)
    delivery = webhooks_out.Delivery(
        TENANT, uuid4(), uuid4(), "https://customer.example/", "m", "{}", 1
    )
    for limit, count in ((0.1, 1), (5.0, 2)):
        tried.clear()
        outcome = webhooks_out.Sender(time_limit=limit).send(delivery, [SECRET])
        assert outcome.error == "No answer within the time limit"
        assert len(tried) == count


def test_one_private_address_among_public_ones_is_enough_to_refuse(
    customer: Customer, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = [(0, 0, 0, "", (ip, 443)) for ip in ("93.184.215.14", "10.0.0.1")]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: found)
    delivery = webhooks_out.Delivery(
        TENANT, uuid4(), uuid4(), "https://customer.example/", "m", "{}", 1
    )
    outcome = webhooks_out.Sender().send(delivery, [SECRET])
    assert outcome.error == "The name points to a private address"


def test_an_untrusted_certificate_or_unknown_name_is_a_failure(
    customer: Customer,
) -> None:
    def send(url: str, **changes: object) -> webhooks_out.Outcome:
        delivery = webhooks_out.Delivery(TENANT, uuid4(), uuid4(), url, "m", "{}", 1)
        return customer.sender(**changes).send(delivery, [SECRET])

    strict = ssl.create_default_context()
    assert send(customer.url, ssl_context=strict).error == "The connection failed"
    assert customer.got == []
    unknown = f"https://nothing.invalid:{customer.port}/"
    assert send(unknown).error == "The connection failed"


def test_gone_switches_the_endpoint_off(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url)
    pay(app_pool)
    pay(app_pool)
    customer.status = 410
    deliver(worker_pool, customer.sender())
    due_now(worker_pool)
    assert deliver(worker_pool, customer.sender()) == 0
    reason = one(worker_pool, "select disabled_reason from webhook_endpoints")
    assert reason == ("gone",)
    waiting = (
        "select count(*) from webhook_deliveries where next_attempt_at is not null"
    )
    assert one(worker_pool, waiting) == (0,)


def test_many_at_once_can_switch_the_endpoint_off(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    for _ in range(2):
        endpoint(app_pool, customer.url)
    for _ in range(webhooks_out.PER_ENDPOINT):
        pay(app_pool)
    with worker_pool.connection() as conn:
        claimed = webhooks_out._claim(conn, 10)
    ready = threading.Barrier(len(claimed))

    def record(delivery: webhooks_out.Delivery) -> None:
        with worker_pool.connection() as conn:
            ready.wait()
            webhooks_out._record(conn, delivery, webhooks_out.Outcome(410))

    with ThreadPoolExecutor(10) as threads:
        list(threads.map(record, claimed))  # raises if they block each other
    query = "select count(*) from webhook_endpoints where disabled_at is not null"
    assert one(worker_pool, query) == (2,)


def test_nothing_goes_to_an_endpoint_that_is_off(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url)
    pay(app_pool)
    with worker_pool.connection() as conn:
        conn.execute("update webhook_endpoints set disabled_at = now()")
        conn.execute("update webhook_deliveries set next_attempt_at = now()")
    assert deliver(worker_pool, customer.sender()) == 0


def test_send_again_after_the_server_was_repaired(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url)
    pay(app_pool)
    customer.status = 500
    first = one(worker_pool, "select id from webhook_deliveries")[0]

    def again(tenant: UUID = TENANT) -> UUID | None:
        with app_pool.connection() as conn:
            as_tenant(conn, tenant)
            return webhooks_out.send_again(conn, tenant, first)

    assert again() is None  # it's still waiting
    while deliver(worker_pool, customer.sender()):
        due_now(worker_pool)
    assert again() is None  # the endpoint is off
    with app_pool.connection() as conn:
        as_tenant(conn)
        conn.execute("update webhook_endpoints set disabled_at = null")
    customer.status = 200
    customer.got.clear()
    assert again(OTHER) is None
    assert again()
    assert deliver(worker_pool, customer.sender()) == 1
    assert len(customer.got) == 1
    query = (
        "select count(distinct message_id), count(delivered_at) from webhook_deliveries"
    )
    assert one(worker_pool, query) == (1, 1)
    assert one(worker_pool, "select disabled_at from webhook_endpoints") == (None,)


def test_an_open_transaction_does_not_stop_the_sending(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    for tenant in (TENANT, OTHER):
        endpoint(app_pool, customer.url, tenant)
        with app_pool.connection() as conn:
            as_tenant(conn, tenant)
            webhooks_out.enqueue(conn, tenant, "invoice.paid", {})
    with app_pool.connection() as conn:
        as_tenant(conn)
        conn.execute("update webhook_endpoints set disabled_at = now()")
        with worker_pool.connection() as other:
            other.execute("set local lock_timeout = '1s'")
            claimed = webhooks_out._claim(other, 9)
    assert [d.tenant_id for d in claimed] == [OTHER]


def test_a_second_claim_counts_what_is_under_way(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url)
    for _ in range(webhooks_out.PER_ENDPOINT + 3):
        pay(app_pool)
    counts = []
    for free in (3, 40, 40):
        with worker_pool.connection() as conn:
            counts.append(len(webhooks_out._claim(conn, free)))
    assert counts == [3, webhooks_out.PER_ENDPOINT - 3, 0]


def test_claims_take_turns(worker_pool: ConnectionPool) -> None:
    with worker_pool.connection() as conn:
        webhooks_out._claim(conn, 1)
        with (
            pytest.raises(psycopg.errors.LockNotAvailable),
            worker_pool.connection() as other,
        ):
            other.execute("set local lock_timeout = '100ms'")
            webhooks_out._claim(other, 1)


def test_what_a_switch_off_could_not_see_is_given_up_by_the_worker(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url)
    pay(app_pool)
    with worker_pool.connection() as conn:
        [delivery] = webhooks_out._claim(conn, 1)
    with app_pool.connection() as conn, app_pool.connection() as other:
        as_tenant(conn)
        as_tenant(other)
        webhooks_out.enqueue(conn, TENANT, "invoice.paid", {})
        other.execute("set local lock_timeout = '1s'")  # it waits for nobody
        other.execute("update webhook_endpoints set disabled_at = now()")
        other.commit()
        with worker_pool.connection() as result:
            webhooks_out._record(result, delivery, webhooks_out.Outcome(500))
    waiting = (
        "select count(*) from webhook_deliveries where next_attempt_at is not null"
    )
    assert one(worker_pool, waiting) == (1,)
    with worker_pool.connection() as conn, worker_pool.connection() as other:
        conn.execute("select from webhook_deliveries for update")
        other.execute(
            "set local lock_timeout = '1s'"
        )  # it leaves locked rows for later
        webhooks_out._give_up_leftovers(other)
    stop = threading.Event()
    threading.Timer(0.2, stop.set).start()
    webhooks_out.Worker(worker_pool, both_keys, customer.sender()).run(stop, 0.05)
    assert one(worker_pool, waiting) == (0,)
    assert customer.got == []


def test_leftovers_are_only_those_of_endpoints_that_are_off(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url)
    pay(app_pool)
    with worker_pool.connection() as conn:
        webhooks_out._give_up_leftovers(conn)
    assert deliver(worker_pool, customer.sender()) == 1


def test_a_busy_endpoint_can_be_edited(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    """There's always a transaction open that has just written an event."""
    endpoint(app_pool, customer.url)
    stop = threading.Event()

    def busy() -> None:
        while not stop.is_set():
            with app_pool.connection() as conn:
                as_tenant(conn)
                webhooks_out.enqueue(conn, TENANT, "invoice.paid", {})
                time.sleep(1)

    with ThreadPoolExecutor(5) as threads:
        load = [threads.submit(busy) for _ in range(5)]
        try:
            for n in range(5):
                time.sleep(0.05 * n)
                start = time.monotonic()
                with app_pool.connection() as conn:
                    as_tenant(conn)
                    conn.execute("update webhook_endpoints set url = url")
                assert time.monotonic() - start < 0.5
        finally:
            stop.set()
        for one_load in load:
            one_load.result()


def test_a_result_is_saved_while_the_endpoint_is_being_edited(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url)
    pay(app_pool)
    with worker_pool.connection() as conn:
        [delivery] = webhooks_out._claim(conn, 1)
    with app_pool.connection() as conn:
        as_tenant(conn)
        conn.execute("update webhook_endpoints set url = url")
        with worker_pool.connection() as other:
            other.execute("set lock_timeout = '1s'")
            webhooks_out._record(other, delivery, webhooks_out.Outcome(200))
    assert last(worker_pool, "last_status") == (200,)


def test_deleting_and_switching_off_while_sending(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    """Nobody blocks each other for ever: any deadlock raises here."""
    stop = threading.Event()

    def send() -> None:
        while not stop.is_set():
            with worker_pool.connection() as conn:
                claimed = webhooks_out._claim(conn, 40)
            for delivery in claimed:
                with worker_pool.connection() as conn:
                    webhooks_out._record(conn, delivery, webhooks_out.Outcome(410))

    with ThreadPoolExecutor(3) as threads:
        senders = [threads.submit(send) for _ in range(3)]
        try:
            for n in range(40):
                for _ in range(3):
                    endpoint(app_pool, customer.url)
                for _ in range(4):
                    pay(app_pool)
                with app_pool.connection() as conn:
                    as_tenant(conn)
                    if n % 2:
                        conn.execute("update webhook_endpoints set disabled_at = now()")
                    conn.execute("delete from webhook_endpoints")
        finally:
            stop.set()
        for sender in senders:
            sender.result()


def test_an_attempt_under_way_when_the_endpoint_is_switched_off(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url)
    pay(app_pool)
    with worker_pool.connection() as conn:
        [delivery] = webhooks_out._claim(conn, 1)
    with app_pool.connection() as conn:  # the customer does it
        as_tenant(conn)
        conn.execute("update webhook_endpoints set disabled_at = now()")
    with worker_pool.connection() as conn:
        webhooks_out._record(conn, delivery, webhooks_out.Outcome(500))
    assert last(worker_pool, "last_status, next_attempt_at") == (500, None)


@pytest.mark.parametrize("another_got_through", [False, True])
def test_giving_up_after_the_last_attempt(
    app_pool: ConnectionPool,
    worker_pool: ConnectionPool,
    customer: Customer,
    another_got_through: bool,
) -> None:
    endpoint(app_pool, customer.url)
    pay(app_pool)
    if another_got_through:
        deliver(worker_pool, customer.sender())
        with worker_pool.connection() as conn:
            conn.execute(
                "update webhook_deliveries set delivered_at = now() + interval '1 hour'"
            )
        pay(app_pool)
    customer.status, attempts = 500, 0
    while deliver(worker_pool, customer.sender()):
        attempts += 1
        due_now(worker_pool)
    assert attempts == len(webhooks_out.WAITS) + 1 == 10
    assert last(worker_pool, "next_attempt_at") == (None,)
    reason = one(worker_pool, "select disabled_reason from webhook_endpoints")
    assert reason == (None if another_got_through else "failing",)


def test_a_late_worker_does_not_overwrite_a_newer_attempt(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url)
    pay(app_pool)
    with worker_pool.connection() as conn:
        [old] = webhooks_out._claim(conn, 9)
        assert webhooks_out._claim(conn, 9) == []  # claimed, so not due
        conn.execute("update webhook_deliveries set claimed_until = now()")
        [new] = webhooks_out._claim(conn, 9)
        assert (old.attempt, new.attempt) == (1, 2)
        webhooks_out._record(conn, new, webhooks_out.Outcome(200))
        webhooks_out._record(conn, old, webhooks_out.Outcome(500))
    assert last(worker_pool, "last_status, next_attempt_at") == (200, None)


def test_slow_customers_do_not_hold_up_the_others(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    """One tenant has ten endpoints that hang. The other's events all arrive meanwhile."""
    hanging = Customer()
    hanging.status = 0
    for _ in range(10):
        endpoint(app_pool, hanging.url, OTHER)
    endpoint(app_pool, customer.url)
    with app_pool.connection() as conn:
        as_tenant(conn, OTHER)
        for _ in range(5):
            webhooks_out.enqueue(conn, OTHER, "invoice.paid", {})
    for _ in range(30):
        pay(app_pool)

    trust = ssl.create_default_context()
    trust.check_hostname, trust.verify_mode = False, ssl.CERT_NONE
    sender = customer.sender(
        ports=(customer.port, hanging.port), ssl_context=trust, time_limit=3.0
    )
    stop = threading.Event()
    worker = webhooks_out.Worker(worker_pool, both_keys, sender)
    thread = threading.Thread(target=worker.run, args=(stop, 0.05))
    start = time.monotonic()
    thread.start()
    try:
        while len(customer.got) < 30 and time.monotonic() - start < 10:
            time.sleep(0.02)
        took = time.monotonic() - start
        assert len(customer.got) == 30
        assert took < 2.5, "the healthy endpoint waited for the hanging ones"
        assert len(hanging.got) == webhooks_out.PER_TENANT
    finally:
        stop.set()
        thread.join()
        hanging.server.shutdown()
        hanging.server.server_close()
    assert one(worker_pool, "select count(claimed_until) from webhook_deliveries") == (
        0,
    )


def test_the_limits_hold_over_all_workers(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    for _ in range(3):
        endpoint(app_pool, customer.url)
    for _ in range(webhooks_out.PER_ENDPOINT + 3):
        pay(app_pool)

    def claim(_: int) -> list[webhooks_out.Delivery]:
        with worker_pool.connection() as conn:
            return webhooks_out._claim(conn, webhooks_out.THREADS)

    with ThreadPoolExecutor(6) as threads:
        claimed = [d for part in threads.map(claim, range(6)) for d in part]
    assert len({d.id for d in claimed}) == len(claimed) == webhooks_out.PER_TENANT
    per_endpoint = Counter(d.endpoint_id for d in claimed)
    assert max(per_endpoint.values()) <= webhooks_out.PER_ENDPOINT


def test_the_worker_survives_a_database_that_is_away(
    app_pool: ConnectionPool,
    worker_pool: ConnectionPool,
    customer: Customer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    endpoint(app_pool, customer.url)
    pay(app_pool)
    stop, real, failures = threading.Event(), webhooks_out._claim, iter([1, 1])

    def claim(conn: psycopg.Connection, free: int) -> list[webhooks_out.Delivery]:
        if next(failures, None):
            raise psycopg.OperationalError
        if customer.got:
            stop.set()
        return real(conn, free)

    monkeypatch.setattr(webhooks_out, "_claim", claim)
    webhooks_out.Worker(worker_pool, both_keys, customer.sender()).run(stop, 0.01)
    assert len(customer.got) == 1


def test_sending_goes_on_when_the_clean_up_fails(
    app_pool: ConnectionPool,
    worker_pool: ConnectionPool,
    customer: Customer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(_: object) -> None:
        raise psycopg.errors.QueryCanceled

    monkeypatch.setattr(webhooks_out, "_give_up_leftovers", fail)
    endpoint(app_pool, customer.url)
    pay(app_pool)
    stop = threading.Event()
    threading.Timer(0.5, stop.set).start()
    webhooks_out.Worker(worker_pool, both_keys, customer.sender()).run(stop, 0.05)
    assert len(customer.got) == 1


def test_a_full_worker_takes_no_more(
    app_pool: ConnectionPool,
    worker_pool: ConnectionPool,
    customer: Customer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(webhooks_out, "THREADS", 1)
    endpoint(app_pool, customer.url)
    pay(app_pool)
    pay(app_pool)
    customer.status, stop = 0, threading.Event()
    threading.Timer(0.4, stop.set).start()
    worker = webhooks_out.Worker(
        worker_pool, both_keys, customer.sender(time_limit=1.0)
    )
    worker.run(stop, 0.05)
    assert len(customer.got) == 1


def test_a_missing_secret_stops_nothing_and_ends(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    broken = endpoint(app_pool, customer.url)
    endpoint(app_pool, customer.url)
    pay(app_pool)

    def keys_of(_: UUID, endpoint_id: UUID) -> list[str]:
        return [] if endpoint_id == broken else [SECRET]

    rounds = 0
    while deliver(worker_pool, customer.sender(), keys_of):
        rounds += 1
        due_now(worker_pool)
    assert rounds == 10
    assert len(customer.got) == 1


def test_a_delivery_that_kills_its_worker_ends(
    app_pool: ConnectionPool, worker_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url)
    pay(app_pool)
    with worker_pool.connection() as conn:
        conn.execute("update webhook_deliveries set attempts = 10")
    assert deliver(worker_pool, customer.sender()) == 1
    assert customer.got == []
    assert last(worker_pool, "attempts, next_attempt_at") == (11, None)


def test_a_result_that_cannot_be_saved_is_tried_again_later(
    app_pool: ConnectionPool,
    worker_pool: ConnectionPool,
    customer: Customer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    endpoint(app_pool, customer.url)
    pay(app_pool)

    def fail(*_: object) -> None:
        raise psycopg.OperationalError

    monkeypatch.setattr(webhooks_out, "_record", fail)
    assert deliver(worker_pool, customer.sender()) == 1
    assert last(worker_pool, "next_attempt_at is null, claimed_until > now()") == (
        False,
        True,
    )


def test_a_slow_name_lookup_ends_at_the_time_limit(
    customer: Customer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: time.sleep(1.5) or [])
    delivery = webhooks_out.Delivery(
        TENANT, uuid4(), uuid4(), customer.url, "m", "{}", 1
    )
    start = time.monotonic()
    outcome = customer.sender(time_limit=0.2).send(delivery, [SECRET])
    assert outcome.error == "No answer within the time limit"
    assert time.monotonic() - start < 1


def test_only_old_rows_are_deleted(
    database: str, app_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url)
    refund(app_pool, "old")
    refund(app_pool, "new")
    for _ in range(3):
        pay(app_pool)
    with psycopg.connect(database) as conn:
        conn.execute(
            "update idempotency_keys set created_at = now() - interval '8 days'"
            " where key = 'old'"
        )
        ids = [r[0] for r in conn.execute("select id from webhook_deliveries")]
        old = "created_at = now() - interval '31 days'"
        conn.execute(
            f"update webhook_deliveries set {old}, next_attempt_at = null where id = %s",  # noqa: S608
            (ids[0],),
        )
        conn.execute(f"update webhook_deliveries set {old} where id = %s", (ids[1],))  # noqa: S608
    with psycopg.connect(make_conninfo(database, options="-c role=cleanup")) as conn:
        assert conn.execute("delete from idempotency_keys").rowcount == 1
        assert conn.execute("delete from webhook_deliveries").rowcount == 1


def test_the_app_login_sees_only_its_tenant(
    app_pool: ConnectionPool, customer: Customer
) -> None:
    endpoint(app_pool, customer.url, OTHER)
    refund(app_pool, tenant=OTHER)
    assert one(app_pool, "select count(*) from webhook_endpoints") == (0,)
    assert one(app_pool, "select count(*) from idempotency_keys") == (0,)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        one(app_pool, "select body from webhook_inbox")


def test_sent_is_the_response_class() -> None:
    assert isinstance(idempotency.Reply(200, b"{}").response(), Response)
