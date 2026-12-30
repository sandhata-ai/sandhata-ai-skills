"""Who is calling, what they may do, and a transaction that sees only their tenant's rows."""

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from hashlib import sha256
from typing import Annotated, Any, Final
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.requests import HTTPConnection
from psycopg import Connection
from psycopg_pool import ConnectionPool

# The __Host- prefix makes browsers insist on Secure, Path=/ and no Domain. Set the cookie with
# HttpOnly and SameSite=Lax as well.
SESSION_COOKIE: Final = "__Host-session"


class Role(StrEnum):  # ADAPT
    VIEWER = "viewer"
    CLERK = "clerk"
    ADMIN = "admin"


# The only place that says what a role may do. Routes name a permission, never a role.
_VIEWER = frozenset({"invoices.read"})
_CLERK = _VIEWER | {"invoices.create"}
PERMISSIONS: Final[Mapping[Role, frozenset[str]]] = {  # ADAPT
    Role.VIEWER: _VIEWER,
    Role.CLERK: _CLERK,
    Role.ADMIN: _CLERK | {"invoices.refund"},
}


@dataclass(frozen=True, slots=True)
class Principal:
    """A caller whose session was checked for this request. Nothing in it comes from the request."""

    user_id: UUID
    tenant_id: UUID
    role: Role


def get_pool(request: HTTPConnection) -> ConnectionPool:
    """ADAPT: the pool that the app opened at startup, signed in as the `app` role."""
    pool: ConnectionPool = request.app.state.pool
    return pool


def current_principal(
    request: HTTPConnection, pool: Annotated[ConnectionPool, Depends(get_pool)]
) -> Principal:
    """Look the session up on every request, so that a removed user or changed role counts now."""
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with pool.connection() as conn:
            row = conn.execute(
                "select user_id, tenant_id, role from access.session(%s)",
                (sha256(token.encode()).digest(),),
            ).fetchone()
        if row:
            return Principal(user_id=row[0], tenant_id=row[1], role=Role(row[2]))
    # The same answer whether the session is missing, wrong, expired or suspended.
    raise HTTPException(status_code=401, detail="Sign in to continue.")


class Allow:
    """A dependency for routes and WebSockets that admits only callers with this permission.

    caller: Annotated[Principal, Depends(Allow("invoices.read"))]
    """

    def __init__(self, permission: str) -> None:
        if not any(permission in granted for granted in PERMISSIONS.values()):
            raise ValueError(
                f"No role has the permission {permission!r}. Is it misspelt?"
            )
        self.permission = permission

    def __call__(
        self, caller: Annotated[Principal, Depends(current_principal)]
    ) -> Principal:
        if self.permission not in PERMISSIONS[caller.role]:
            raise HTTPException(status_code=403, detail="Your role doesn't allow this.")
        return caller


@contextmanager
def tenant_transaction(
    pool: ConnectionPool, caller: Principal
) -> Iterator[Connection[Any]]:
    """Open a transaction in which row-level security shows only the caller's tenant.

    `true` limits the setting to this transaction, so the next user of a pooled connection can't
    inherit it. Use this for every query on tenant data.
    """
    with pool.connection() as conn, conn.transaction():
        conn.execute(
            "select set_config('app.tenant_id', %s, true)", (str(caller.tenant_id),)
        )
        yield conn
