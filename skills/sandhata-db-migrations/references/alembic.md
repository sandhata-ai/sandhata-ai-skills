# Alembic

## Settings (`assets/alembic/env.py`)

- **`transaction_per_migration=True`.** By default the whole run is one transaction: the locks of the first migration last until the final one ends. It's also needed for `autocommit_block`, which commits whatever is open.
- **`lock_timeout` in `env.py`,** so that nobody has to remember it.
- **One runner.** An advisory lock, asked for again and again. A session that *waits* inside `pg_advisory_lock` deadlocks with an index that another runner builds `concurrently`.
- **A direct connection.** Settings and the lock belong to the session, and a transaction pooler shares sessions out.
- **Name your constraints.** Set `naming_convention` on the metadata. Without it they get names that a later migration has to guess.
- **Don't let autogenerate drop what it doesn't know.** If only some tables have models, use `include_object` to leave out the rest. Without it, autogenerate writes `drop_table` for them.

## Autogenerate is a draft

| It finds | It misses, or gets wrong |
|---|---|
| Tables and columns added or removed, nullable, types, indexes, named unique constraints, foreign keys | Renames (it writes drop and add, which **loses the data**), check constraints (**new, changed or renamed**), server defaults (unless `compare_server_default`), sequences, triggers, functions, policies, grants |

Read each line against `postgres-changes.md`, and replace index and constraint operations with the functions of `migration_ops.py`.

## Several branches

Two branches that both follow the same migration give two heads, and `upgrade head` stops. Whoever merges second:

1. takes in the base branch,
2. sets `down_revision` in their first new migration to the base's head (and renames the file, if the repo numbers them),
3. drops their local database, or downgrades it *before* step 1, and upgrades from the start,
4. runs the tests again: the two changes may conflict even if the files don't.

Dates or random ids in file names avoid clashing numbers, but not two heads. `check_migrations.py` tells you which `down_revision` to set. Make it a required check on up-to-date branches, or use a merge queue: two PRs that are both green can still make two heads together.

A merge migration (`alembic merge`) is for branches that **have both shipped**.

If you changed the order after a shared development database had run it, that database is stamped with a revision that no longer follows. Rebuild it if you can. `alembic stamp` changes only the label, not the schema: use it only after comparing the schema, and never to silence an error.

## Transactions

`autocommit_block()` first commits what the migration has done so far. So a migration that uses it has no other steps: one `create_index` or one `set_not_null` per file.

## Writing data in a migration

- Only a few rows, with `op.execute("-- rows: how many")` above, for the CI check. Use `op.execute` with SQL, or a small `sa.table(...)` in the file, whose columns have a type (without one, `--sql` fails). Don't import models.
- Rows that customers may have edited: change only those that still have the old value.
- `alembic upgrade --sql` has no database to read from, so a migration that reads can't be printed or linted. Write it as one SQL statement (`insert … select`), or as a backfill.

## In the deploy

1. Migrate, as one job, as the owner's login. It isn't cancelled by the next deploy.
2. If that fails, stop. The old release goes on running, and the schema still suits it.
3. Release the code. The service's own login can't change the schema.
4. The service can check at start that the database is at least at the revision it needs. It doesn't migrate.

Use the same image for the job as for the service, so that they contain the same migrations. **After a rollback the older image doesn't know the newest revision:** `alembic` then stops with "Can't locate revision". So a rollback skips the migration step. `sandhata-cloud-deploy` has a deploy script for Cloud Run that works in this order.

`alembic current --check-heads` tells whether a database is up to date.
