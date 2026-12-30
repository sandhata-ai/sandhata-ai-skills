# Sources

All the text and code here is original. These were read for ideas and facts, in December 2026.

| Source | Licence | Used for |
|---|---|---|
| [PostgreSQL 19 manual](https://www.postgresql.org/docs/current/sql-altertable.html): `ALTER TABLE`, `CREATE INDEX`, `REPACK`, explicit locking, client settings; release notes 18 and 19 | PostgreSQL | Locks, scans and rewrites |
| [Alembic documentation](https://alembic.sqlalchemy.org/en/latest/): autogenerate, branches, runtime, offline mode, naming, cookbook | MIT | Settings and limits |
| [Squawk](https://squawkhq.com/docs/rules) 2.77 | Apache-2.0 or MIT | The linter, which the CI check runs |
| [strong_migrations](https://github.com/ankane/strong_migrations) | MIT | List of unsafe operations, to compare |
| [pg-aiguide](https://github.com/timescale/pg-aiguide), `postgres-database-migration` skill | Apache-2.0 | Outline, to compare |
| [ECC](https://github.com/affaan-m/ECC), `database-migrations` skill | MIT | Outline, to compare |

The rules on numbering, merge migrations, frozen copies and backfills come from how Sandhata's own projects work.

## Checked by running

On Postgres 16, 18 and 19, with Alembic 1.20 and SQLAlchemy 2.1:

- A read waits behind an `alter table` that itself waits. With `lock_timeout`, the `alter` gives up and the read goes on.
- `create index concurrently` with a short `lock_timeout` gives up while another transaction is open, and leaves an invalid index.
- A session waiting in `pg_advisory_lock` deadlocks with `create index concurrently` in the session that holds it.
- `add constraint … not valid` and `validate` in one transaction block reads.
- Which column changes rewrite the table, as in the table in `postgres-changes.md`.
- `set not null` skips its scan after a valid check.
- With forced row-level security, `row_security = off` turns the owner's silent update of 0 rows into an error.
- The templates: two runners at once, a unique index that fails and is repeated, the same in another schema with names that need quotes, `not null` that finds a null and is repeated, a backfill with gaps in the keys, run twice, and a refused remote host.
- The checks against planted migrations (Postgres 18): `check_migrations.py` found all 25 bad ones and passed all 14 good ones, and the tests found all 7 broken ones.

**Not checked by running:** partitions, `repack`, MySQL and SQLite. That text follows the manuals. The templates weren't run on a table of production size.
