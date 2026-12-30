"""Every route, called signed out, with every role, and by another tenant.

Runs against a throwaway Postgres with the real migrations: TEST_ADMIN_URL signs in as a superuser,
to create test data, and TEST_APP_URL as the service's own login. Without them the tests fail.
"""

import os
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from hashlib import sha256
from secrets import token_urlsafe
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from access import PERMISSIONS, SESSION_COOKIE, Allow, Role  # ADAPT: imports
from fastapi.dependencies.models import Dependant
from fastapi.routing import (
    APIWebSocketRoute,
    iter_route_contexts,
)  # FastAPI 0.138 or later
from fastapi.testclient import TestClient
from main import app
from psycopg import sql
from starlette.websockets import WebSocketDisconnect

# ADAPT: every route and the permission it needs. Written by hand, on purpose: a route that's added
# without a check, or whose check is weakened, no longer matches and fails the first test.
ROUTES = {
    "GET /invoices": "invoices.read",
    "POST /invoices": "invoices.create",
    "GET /invoices/{invoice_id}": "invoices.read",
    "POST /invoices/{invoice_id}/refund": "invoices.refund",
}
# WebSockets, checked with the same `Allow`: "/ws/calls": "calls.listen"
SOCKETS: dict[str, str] = {}
# Open to anyone, each with the reason.
PUBLIC = {"GET /healthz": "for the load balancer, and returns no data"}


@dataclass(frozen=True)
class Tenant:
    id: UUID
    customer_id: UUID
    invoice_id: UUID
    tokens: dict[Role, str]


# ADAPT: a valid body for each route that takes one, naming this tenant's records.
BODIES: Mapping[str, Callable[[Tenant], dict[str, Any]]] = {
    "POST /invoices": lambda tenant: {
        "customer_id": str(tenant.customer_id),
        "number": token_urlsafe(8),
        "amount": 5,
    },
}
# ADAPT: every table with tenant data.
TENANT_TABLES = ["customers", "invoices"]


@pytest.fixture
def admin() -> Iterator[psycopg.Connection[Any]]:
    with psycopg.connect(os.environ["TEST_ADMIN_URL"], autocommit=True) as conn:
        yield conn


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app, base_url="https://testserver") as test_client:
        yield test_client


def make_tenant(admin: psycopg.Connection[Any]) -> Tenant:
    """ADAPT: a new tenant with a user in each role and one record of each kind."""
    tenant = Tenant(
        uuid4(), uuid4(), uuid4(), {role: token_urlsafe(32) for role in Role}
    )
    admin.execute(
        "insert into tenants (id, name) values (%s, 'Example Ltd')", (tenant.id,)
    )
    for role, token in tenant.tokens.items():
        user = uuid4()
        admin.execute(
            "insert into users (id, email) values (%s, %s)",
            (user, f"{user}@example.test"),
        )
        admin.execute(
            "insert into memberships values (%s, %s, %s)", (tenant.id, user, role)
        )
        admin.execute(
            "insert into sessions values (%s, %s, %s, now() + interval '1 hour')",
            (sha256(token.encode()).digest(), tenant.id, user),
        )
    admin.execute(
        "insert into customers values (%s, %s, 'A customer')",
        (tenant.id, tenant.customer_id),
    )
    admin.execute(
        "insert into invoices (tenant_id, id, customer_id, number, amount) values (%s, %s, %s, '1', 5)",
        (tenant.id, tenant.invoice_id, tenant.customer_id),
    )
    return tenant


@pytest.fixture
def ours(admin: psycopg.Connection[Any]) -> Tenant:
    return make_tenant(admin)


@pytest.fixture
def theirs(admin: psycopg.Connection[Any]) -> Tenant:
    return make_tenant(admin)


def rows(admin: psycopg.Connection[Any], tenant: Tenant) -> list[Any]:
    """ADAPT: everything that a request could change for this tenant."""
    return admin.execute(
        "select to_jsonb(i) from invoices i where tenant_id = %s order by id",
        (tenant.id,),
    ).fetchall()


def cookie(token: str | None) -> dict[str, str]:
    return {"Cookie": f"{SESSION_COOKIE}={token}"} if token else {}


def call(
    client: TestClient, route: str, token: str | None, path_of: Tenant, body_of: Tenant
) -> int:
    """Send a valid request, with one tenant's IDs in the path and one's in the body."""
    method, path = route.split(" ")
    response = client.request(
        method,
        path.format(invoice_id=path_of.invoice_id),  # ADAPT
        json=BODIES[route](body_of) if route in BODIES else None,
        headers=cookie(token),
    )
    status: int = response.status_code
    return status


def checks(dependant: Dependant) -> Iterator[object]:
    for child in dependant.dependencies:
        yield child.call
        yield from checks(child)


def test_every_route_has_the_check_that_we_listed() -> None:
    found = {}
    for route in iter_route_contexts(app.routes):
        # A mounted app shows no methods or checks here. List it in PUBLIC, and test it by itself.
        original = route.original_route
        socket = isinstance(original, APIWebSocketRoute)
        kinds = route.methods or ["WEBSOCKET" if socket else type(original).__name__]
        dependant = getattr(original, "dependant", None) and route.dependant
        needs = (
            [c.permission for c in checks(dependant) if isinstance(c, Allow)]
            if dependant
            else []
        )
        for kind in kinds:
            found[f"{kind} {route.path}"] = needs
    expected = {name: [permission] for name, permission in ROUTES.items()}
    expected |= {
        f"WEBSOCKET {path}": [permission] for path, permission in SOCKETS.items()
    }
    assert found == expected | {name: [] for name in PUBLIC}


def test_sockets_admit_only_the_roles_that_may_connect(
    client: TestClient, ours: Tenant
) -> None:
    for path, permission in SOCKETS.items():
        allowed = {
            token
            for role, token in ours.tokens.items()
            if permission in PERMISSIONS[role]
        }
        for token in [None, token_urlsafe(32), *ours.tokens.values()]:
            if token in allowed:
                with client.websocket_connect(path, headers=cookie(token)):
                    pass
            else:
                refused = pytest.raises(WebSocketDisconnect)
                with refused, client.websocket_connect(path, headers=cookie(token)):
                    pass


@pytest.mark.parametrize("route", ROUTES)
def test_signed_out_is_refused(
    client: TestClient, admin: psycopg.Connection[Any], ours: Tenant, route: str
) -> None:
    before = rows(admin, ours)
    assert call(client, route, None, ours, ours) == 401
    assert call(client, route, token_urlsafe(32), ours, ours) == 401
    assert rows(admin, ours) == before


@pytest.mark.parametrize("role", Role)
@pytest.mark.parametrize("route", ROUTES)
def test_each_role_can_do_what_it_should_and_no_more(
    client: TestClient,
    admin: psycopg.Connection[Any],
    ours: Tenant,
    route: str,
    role: Role,
) -> None:
    before = rows(admin, ours)
    status = call(client, route, ours.tokens[role], ours, ours)
    if ROUTES[route] in PERMISSIONS[role]:
        assert status < 300
    else:
        assert status == 403
        assert rows(admin, ours) == before


@pytest.mark.parametrize("route", [route for route in ROUTES if "{" in route])
def test_another_tenants_record_is_not_found(
    client: TestClient,
    admin: psycopg.Connection[Any],
    ours: Tenant,
    theirs: Tenant,
    route: str,
) -> None:
    before = rows(admin, ours), rows(admin, theirs)
    assert (
        call(client, route, ours.tokens[Role.ADMIN], path_of=theirs, body_of=ours)
        == 404
    )
    assert (rows(admin, ours), rows(admin, theirs)) == before


@pytest.mark.parametrize("route", BODIES)
def test_another_tenants_id_in_the_body_is_not_used(
    client: TestClient,
    admin: psycopg.Connection[Any],
    ours: Tenant,
    theirs: Tenant,
    route: str,
) -> None:
    before = rows(admin, theirs)
    token = ours.tokens[Role.ADMIN]
    # The same answer as for IDs that don't exist. A body that names no other record succeeds twice.
    # Keep this order: afterwards, the second call would overwrite an ID that got in.
    unknown = Tenant(uuid4(), uuid4(), uuid4(), {})
    missing = call(client, route, token, path_of=ours, body_of=unknown)
    assert call(client, route, token, path_of=ours, body_of=theirs) == missing
    assert rows(admin, theirs) == before
    for their_id in (theirs.id, theirs.customer_id, theirs.invoice_id):  # ADAPT
        assert str(their_id) not in str(rows(admin, ours))


def test_a_list_holds_only_our_records(
    client: TestClient, ours: Tenant, theirs: Tenant
) -> None:
    headers = cookie(ours.tokens[Role.VIEWER])
    listed = client.get("/invoices", headers=headers).json()
    assert [invoice["id"] for invoice in listed] == [str(ours.invoice_id)]
    # Asking for the other tenant is refused, or makes no difference if the API has no such filter.
    asked = client.get(
        "/invoices", params={"tenant_id": str(theirs.id)}, headers=headers
    )
    assert asked.status_code in {400, 403, 404, 422} or asked.json() == listed


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ("update tenants set active = false where id = %s", 401),
        (
            "update users set active = false where id in (select user_id from memberships where tenant_id = %s)",
            401,
        ),
        ("delete from memberships where tenant_id = %s", 401),
        ("update sessions set expires_at = now() where tenant_id = %s", 401),
        ("update memberships set role = 'viewer' where tenant_id = %s", 403),
    ],
)
def test_losing_access_counts_from_the_next_request(
    client: TestClient,
    admin: psycopg.Connection[Any],
    ours: Tenant,
    change: Any,
    status: int,
) -> None:
    refund = "POST /invoices/{invoice_id}/refund"
    assert call(client, refund, ours.tokens[Role.ADMIN], ours, ours) < 300
    admin.execute(change, (ours.id,))
    assert call(client, refund, ours.tokens[Role.ADMIN], ours, ours) == status


@pytest.mark.parametrize("table", TENANT_TABLES)
def test_without_a_tenant_the_service_login_sees_nothing(
    ours: Tenant, table: str
) -> None:
    count = sql.SQL("select count(*) from {}").format(sql.Identifier(table))
    with psycopg.connect(os.environ["TEST_APP_URL"], autocommit=True) as conn:
        assert conn.execute(count).fetchone() == (0,)
        with conn.transaction():
            conn.execute(
                "select set_config('app.tenant_id', %s, true)", (str(ours.id),)
            )
            assert conn.execute(count).fetchone() == (1,)
        assert conn.execute(count).fetchone() == (0,)


def test_a_misspelt_permission_stops_the_app_from_starting() -> None:
    with pytest.raises(ValueError, match="misspelt"):
        Allow("invoices.raed")
