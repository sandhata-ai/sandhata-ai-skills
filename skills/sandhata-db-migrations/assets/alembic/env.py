"""Alembic environment: one runner at a time, short lock waits, one transaction per migration."""

import logging
import os
import time
from logging.config import fileConfig

from alembic import context
from alembic.util import CommandError
from app.models import Base  # ADAPT: import every module that defines a table
from sqlalchemy import Connection, create_engine, make_url, text
from sqlalchemy.pool import NullPool

log = logging.getLogger("alembic.env")
if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

# A statement that waits for a lock makes every later query on that table wait behind it. So give up
# soon, and try again later. The second line makes a query fail that row-level security would
# otherwise silently filter: without it, a backfill can "succeed" on 0 rows.
SETTINGS = ("set lock_timeout = '5s'", "set row_security = off")
LOCAL = {"localhost", "127.0.0.1", "::1"}
HOST_OPTIONS = {"host", "hostaddr", "service"}
LOCK_KEY = (
    7_206_001  # ADAPT: any number, the same for everything that migrates this database
)


def checked_url() -> str:
    """Read the owner's connection string, and refuse a remote host that nobody named."""
    url = make_url(os.environ["MIGRATION_DATABASE_URL"])
    if set(url.query) & HOST_OPTIONS or {"PGHOSTADDR", "PGSERVICE"} & set(os.environ):
        raise CommandError(
            "Put the host in the address itself, so that it can be checked."
        )
    if not url.host:
        raise CommandError("MIGRATION_DATABASE_URL has to name the host.")
    if url.host not in LOCAL and os.environ.get("MIGRATE_ALLOW_HOST") != url.host:
        raise CommandError(
            f"Refusing to migrate {url.host}. The deploy job sets MIGRATE_ALLOW_HOST."
        )
    return url.render_as_string(hide_password=False)


def take_turn(connection: Connection) -> None:
    """Wait until no other runner is migrating this database.

    This asks again and again instead of waiting inside pg_advisory_lock, because a session that
    waits there deadlocks with CREATE INDEX CONCURRENTLY in the other runner.
    """
    for _ in range(60):
        got = connection.scalar(
            text("select pg_try_advisory_lock(:key)"), {"key": LOCK_KEY}
        )
        connection.commit()
        if got:
            return
        log.info("Another runner is migrating this database. Waiting.")
        time.sleep(5)
    raise CommandError("Another runner has been migrating this database for 5 minutes.")


def run_offline() -> None:
    """Print the SQL, for review and for the linter."""
    context.configure(
        dialect_name="postgresql",
        target_metadata=Base.metadata,
        literal_binds=True,
        transaction_per_migration=True,
    )
    for setting in SETTINGS:
        context.execute(setting)
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    # Connect directly and not through a transaction pooler: the settings and the lock belong to
    # the session.
    engine = create_engine(
        checked_url(), poolclass=NullPool, connect_args={"connect_timeout": 10}
    )
    with engine.connect() as connection:
        take_turn(connection)
        for setting in SETTINGS:
            connection.execute(text(setting))
        connection.commit()
        context.configure(
            connection=connection,
            target_metadata=Base.metadata,
            transaction_per_migration=True,  # needed for the steps in safe_ops
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
