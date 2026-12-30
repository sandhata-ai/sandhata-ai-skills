# When a migration goes wrong

**Find out first, then act.** Everything below on a shared or production database is for the user to run or to approve, step by step.

## What state is it in?

```sql
select version_num from alembic_version;                                         -- where does Alembic think it is?
select indexrelid::regclass from pg_index where not indisvalid;                  -- half-built indexes
select conrelid::regclass, conname from pg_constraint where not convalidated;    -- unchecked constraints
select pid, state, now() - xact_start as age, wait_event_type, pg_blocking_pids(pid) as waits_for, left(query, 80)
  from pg_stat_activity where xact_start is not null order by xact_start;        -- who holds up whom?
```

The last one shows parts of queries, which can contain personal data. Don't paste the result into an issue or an AI tool without looking at it.

| What you see | What it means | What to do |
|---|---|---|
| `lock timeout` | Something held the table. In a transaction, nothing changed | Find the long transaction, and try again when it's quieter. Don't raise the timeout |
| The service hangs since the migration started | It waits for a lock, and everyone waits behind it | Cancel the *migration* (`pg_cancel_backend`). Then look for what it waited for |
| Failed in an index or a constraint | Steps before it stay, because they committed | The functions of `migration_ops.py` can simply run again. Otherwise drop the invalid index or constraint first |
| Duplicates or nulls | The data isn't as assumed | Clean it with a reviewed backfill, find out who writes such rows, then repeat |
| `Multiple head revisions` | Two branches | `alembic.md`, "Several branches" |
| `Can't locate revision` | The database is ahead of this code (after a rollback), or a shipped migration was removed | After a rollback: skip the migration step. Otherwise restore the file |
| `Target database is not up to date`, or drift | Someone changed the schema by hand, or a migration is missing | Compare the schema, then put the difference into a new migration that copes with both states |
| `… does not exist` in the service | Code came before its migration, or a contract step came too early | Migrate, or roll back. If something was dropped, add it again, empty, so that the old release runs |
| `query would be affected by row-level security policy` | `row_security = off` found that policies would hide rows from this login. An unvalidated constraint can be left behind | Run it with the separate migration login that has `BYPASSRLS` (`sandhata-access-control`, `postgres-rls.md`) |
| It reports success, but no row changed | Row-level security hid the rows | `sandhata-access-control`, `postgres-rls.md` |

## Undoing

1. **Roll back the code first.** If the migration only added, that's all.
2. **Not `downgrade` in production,** unless you've checked that it drops nothing written since, and the release that's running then works with it.
3. **Fix forward:** a new, small migration, through review and tests, even when it's urgent.
4. **Data lost or wrong:** stop what's still writing it. Restore the backup into a *second* database, and copy back what's missing. Restoring over the live one loses everything written since.

Never edit the failed migration if it ran through anywhere, never change `alembic_version` by hand to get past an error, and don't make "temporary" changes by hand that no migration contains.

Afterwards, add the case to the tests: the data that was missing from them, or the statement that the linter let through.
