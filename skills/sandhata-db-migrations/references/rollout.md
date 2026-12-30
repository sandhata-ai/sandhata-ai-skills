# Rolling out a change

A deploy isn't one moment. Old and new code run side by side while it lasts, and only old code runs after a rollback. So every change to something in use takes three phases, in **separate releases**.

| Phase | What happens | Can the code be rolled back? |
|---|---|---|
| **Expand** | The migration adds. The new code writes the old and the new form, and still reads the old one | Yes |
| **Migrate** | A job fills the rows from before. Check that none is left. Then a release reads the new form, and still writes both | Yes |
| **Contract** | A release stops using the old form. After that has settled, a migration removes it | Not beyond the release that stopped using it |

**Order:** an additive migration goes out *before* the code that needs it. A removal goes out *after* the last code that uses it, and after you no longer want to roll back to that code.

## Recipes

**Add a column.** Nullable, or with a constant default. A `not null` column without a default breaks every insert by the previous release.

**Rename a column.**
1. Add the new column. Release code that writes both.
2. Backfill the new one, and compare the two.
3. Release code that reads the new one and still writes both.
4. Release code that no longer mentions the old one.
5. Drop the old column.

Often the better answer is not to rename: keep the column, and give the attribute in the ORM another name.

**Change a type.** The same as a rename. Longer or unlimited text (`varchar(10)` to `varchar(20)` or `text`) is the exception: it's instant.

**Make a column required.** Release code that always writes it, backfill, then `set_not_null`. Tightening is a *contract* step: a release that still writes nulls breaks.

**Drop a column.** ORMs name every mapped column in `select` and `insert`, so the previous release fails even if nothing uses the value. First release code whose model doesn't have it. If it's `not null` without a default, make it nullable *before* that release, or its inserts fail.

**Drop a table.** Stop using it, rename nothing, wait a release, check that nothing reads it (including reports and other services), then drop it. Keep a backup for as long as the retention rules allow.

**Split or merge tables, or move data between them.** Write both, in one transaction. Compare counts and samples before reads move.

**Enum values.** Adding one is safe, but the previous release must cope with reading it. So first release code that knows the value, then write it. Postgres can't remove one. A `text` column with a check is easier to change.

**Writing both.** Do it in the code, in one place, in the same transaction. If other programs write the table as well, use a trigger, and remove it in the contract step.

## Backfills

- **Start it after the release that writes the new column for every new row,** and after the old release has stopped. Otherwise new gaps appear behind it.
- **Small steps in key order, each committed.** One large update holds its row locks until the end, leaves a dead copy of every row for vacuum, and delays replicas.
- **Only rows that aren't done** (`where new is null`). That makes repeating harmless, and doesn't overwrite what the service has written meanwhile. If null is a valid result, use another marker.
- **Watch it:** replica delay, the longest transaction, dead rows, the service's response times. Be able to stop it at any time.
- **Count what's left.** The next step waits until that is 0, and a constraint then keeps it so.
- **The same rules as the code.** A backfill that computes, masks or cleans values must do exactly what the application does. Prove it with a test that runs both on the same examples.
- Personal data in a backfill stays in the database: don't print rows, and don't export them to work on.

`assets/scripts/backfill.py` does this. Run it as a job of its own, not inside the deploy.

## What the PR says

```markdown
## Rollout
1. Migration 0042 (expand). Locks: `invoices` for milliseconds. About 2 million rows (from the statistics).
2. Release: writes `status` and `state`.
3. `scripts/backfill.py`, about 2,000 steps. Stop if replica delay passes 30 s.
4. Check: `select count(*) from invoices where status is null` gives 0.
Next PR (issue linked): read `status`. The one after: drop `state`.

## Undo
After 1 or 2: roll back the code, leave the column. During 3: stop the job.
```
