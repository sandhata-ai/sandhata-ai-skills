"""Run every migration up, down and up again on a throwaway Postgres.

TEST_ADMIN_URL signs in to a test server as a superuser. Without it the tests fail. Each test makes
a database of its own and drops it.
"""

import os
from collections.abc import Iterator
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, make_url, text
from sqlalchemy.pool import NullPool

CONFIG = Config("alembic.ini")
# ADAPT: with merge migrations in the history, the last one. What comes before is only upgraded.
AFTER = "base"
REVISIONS = [
    script.revision
    for script in ScriptDirectory.from_config(CONFIG).walk_revisions(AFTER, "heads")
    if script.revision != AFTER
][::-1]

# ADAPT: migrations that can't be undone, or that rewrite a table, each with the reason.
ONE_WAY: dict[str, str] = {}
MAY_REWRITE: dict[str, str] = {}

# What the tests compare. Column order is left out, because a column that comes back is last. Grants,
# comments, extensions and other schemas than `public` are left out too: add what you use.
SCHEMA = text("""
    select 'column', format('%s.%s %s null=%s default=%s', c.oid::regclass, a.attname,
        format_type(a.atttypid, a.atttypmod), not a.attnotnull, pg_get_expr(d.adbin, d.adrelid))
      from pg_attribute a join pg_class c on c.oid = a.attrelid
      left join pg_attrdef d on d.adrelid = a.attrelid and d.adnum = a.attnum
      where c.relnamespace = 'public'::regnamespace and c.relkind in ('r', 'p', 'v', 'm')
        and a.attnum > 0 and not a.attisdropped
    union all select 'constraint', format('%s %s %s valid=%s', conrelid::regclass, conname,
        pg_get_constraintdef(oid), convalidated)
      from pg_constraint where connamespace = 'public'::regnamespace
    union all select 'index', format('%s valid=%s', pg_get_indexdef(indexrelid), indisvalid)
      from pg_index join pg_class c on c.oid = indexrelid
      where c.relnamespace = 'public'::regnamespace
    union all select 'table', format('%s kind=%s rls=%s force=%s', oid::regclass, relkind,
        relrowsecurity, relforcerowsecurity)
      from pg_class where relnamespace = 'public'::regnamespace and relkind in ('r', 'p', 'S')
    union all select 'view', format('%s %s', oid::regclass, pg_get_viewdef(oid))
      from pg_class where relnamespace = 'public'::regnamespace and relkind in ('v', 'm')
    union all select 'policy', format('%s %s', tablename, p) from pg_policies p
    union all select 'function', pg_get_functiondef(p.oid)
      from pg_proc p where p.pronamespace = 'public'::regnamespace and p.prokind in ('f', 'p')
    union all select 'trigger', pg_get_triggerdef(oid) from pg_trigger where not tgisinternal
    union all select 'type', format('%s %s', enumtypid::regtype, enumlabel) from pg_enum
    order by 1, 2
""")

NO_REWRITE = text("""
    create function refuse_rewrite() returns event_trigger language plpgsql as $$
    begin
      raise exception 'this rewrites table %, and blocks it meanwhile',
        pg_event_trigger_table_rewrite_oid()::regclass;
    end $$;
    create event trigger refuse_rewrite on table_rewrite execute function refuse_rewrite();
""")


@pytest.fixture
def database(monkeypatch: pytest.MonkeyPatch) -> Iterator[Engine]:
    server = make_url(os.environ["TEST_ADMIN_URL"])
    name = f"test_{uuid4().hex}"
    admin = create_engine(server, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    with admin.connect() as conn:
        conn.execute(text(f"create database {name}"))
    url = server.set(database=name)
    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL", url.render_as_string(hide_password=False)
    )
    monkeypatch.setenv("MIGRATE_ALLOW_HOST", url.host or "")
    yield create_engine(url, poolclass=NullPool)
    with admin.connect() as conn:
        conn.execute(text(f"drop database {name} with (force)"))


def schema(database: Engine) -> list[str]:
    with database.connect() as conn:
        found = [": ".join(row) for row in conn.execute(SCHEMA)]
    return [line for line in found if "alembic_version" not in line]


def test_there_is_one_line_of_migrations() -> None:
    assert len(ScriptDirectory.from_config(CONFIG).get_heads()) == 1


def test_each_migration_goes_up_down_and_up_again(database: Engine) -> None:
    if AFTER != "base":
        command.upgrade(CONFIG, AFTER)
    for revision in REVISIONS:
        before = schema(database)
        command.upgrade(CONFIG, revision)
        after = schema(database)
        if revision in ONE_WAY:
            continue
        command.downgrade(CONFIG, "-1")
        assert schema(database) == before, (
            f"the downgrade of {revision} doesn't undo it"
        )
        command.upgrade(CONFIG, revision)
        assert schema(database) == after, (
            f"{revision} gives another result the second time"
        )


def test_the_models_match_the_migrations(database: Engine) -> None:
    command.upgrade(CONFIG, "head")
    command.check(CONFIG)


def test_no_migration_rewrites_a_table(database: Engine) -> None:
    if AFTER != "base":
        command.upgrade(CONFIG, AFTER)
    with database.begin() as conn:
        conn.execute(NO_REWRITE)
    for revision in REVISIONS:
        with database.begin() as conn:
            state = "disable" if revision in MAY_REWRITE else "enable"
            conn.execute(text(f"alter event trigger refuse_rewrite {state}"))
        command.upgrade(CONFIG, revision)
