"""Changes to a table in use, without blocking the queries on it. Import them in migrations.

Each step commits by itself, because the strong lock of the first step would otherwise last through
the slow second one. So a failure can leave a migration half done. Every function here can run
again: it finishes what's missing. Put nothing else in the same migration.

Give the schema with `schema=`, not as "billing.invoices". Shipped migrations import this file. Add
to it, but don't change what a function does.
"""

from typing import Any

from alembic import context, op
from sqlalchemy import text


def create_index(
    name: str,
    table: str,
    columns: list[Any],
    *,
    schema: str | None = None,
    **options: Any,
) -> None:
    """Build an index while reads and writes go on. Takes the options of `op.create_index`."""
    with op.get_context().autocommit_block():
        # This waits for older transactions to finish. The wait holds up no reads or writes, and
        # giving up leaves a broken index behind.
        op.execute("set lock_timeout = '1h'")
        if (
            _is_valid(name, table, schema) is False
        ):  # left by an earlier attempt that failed
            op.drop_index(name, schema=schema, postgresql_concurrently=True)
        op.create_index(
            name,
            table,
            columns,
            schema=schema,
            postgresql_concurrently=True,
            if_not_exists=True,
            **options,
        )
        op.execute("set lock_timeout = '5s'")
        if not context.is_offline_mode() and not _is_valid(name, table, schema):
            raise RuntimeError(f"The index {name} isn't there, or isn't valid.")


def drop_index(name: str, *, schema: str | None = None) -> None:
    """Drop an index while reads and writes go on."""
    with op.get_context().autocommit_block():
        op.execute("set lock_timeout = '1h'")
        op.drop_index(name, schema=schema, postgresql_concurrently=True, if_exists=True)
        op.execute("set lock_timeout = '5s'")


def add_constraint(
    table: str, name: str, definition: str, *, schema: str | None = None
) -> None:
    """Add a check or foreign key: first for new rows, then check the rows that are there.

    The definition is SQL, so quote the names in it that need quotes.

    add_constraint("invoices", "fk_customer", "foreign key (customer_id) references customers (id)")
    """
    full, quoted = _quote(table, schema), _quote(name)
    with op.get_context().autocommit_block():
        _drop_constraint(full, quoted)  # left by an earlier attempt that failed
        op.execute(f"alter table {full} add constraint {quoted} {definition} not valid")
        op.execute(f"alter table {full} validate constraint {quoted}")


def set_not_null(table: str, column: str, *, schema: str | None = None) -> None:
    """Make a filled column `not null` without scanning the table under a strong lock."""
    name = f"tmp_{table}_{column}"[:50] + "_not_null"
    add_constraint(table, name, f"check ({_quote(column)} is not null)", schema=schema)
    # Postgres sees that the valid check proves it, and skips the scan.
    op.alter_column(table, column, nullable=False, schema=schema)
    _drop_constraint(_quote(table, schema), _quote(name))


def _quote(name: str, schema: str | None = None) -> str:
    quote = op.get_context().dialect.identifier_preparer.quote
    return f"{quote(schema)}.{quote(name)}" if schema else quote(name)


def _drop_constraint(table: str, name: str) -> None:
    op.execute(
        "-- squawk-ignore ban-drop-constraint\n"
        f"alter table {table} drop constraint if exists {name}"
    )


def _is_valid(index: str, table: str, schema: str | None) -> bool | None:
    """Return None if there is no such index, or if the SQL is only being printed."""
    if context.is_offline_mode():
        return None
    query = text("""
        select i.indisvalid from pg_index i join pg_class c on c.oid = i.indexrelid
        where c.relname = :index and i.indrelid = to_regclass(:table)
    """)
    names = {"index": index, "table": _quote(table, schema)}
    valid: bool | None = op.get_bind().scalar(query, names)
    return valid
