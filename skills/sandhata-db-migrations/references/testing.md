# Testing migrations

On a **real Postgres, in the version that production runs**. SQLite and `create_all` prove nothing about migrations.

| Test | What it finds |
|---|---|
| Up, down, up again, for each migration | A downgrade that forgets something, a migration that depends on leftovers |
| Models agree with migrations (`alembic check`) | A changed model without a migration. It has the blind spots of autogenerate |
| No table is rewritten | A type change or a default that blocks the table. An event trigger finds it even on an empty table |
| **The previous release on the new schema** | A change that breaks a deploy half way, or a rollback |
| With rows in the table | Everything that an empty table forgives: `not null`, unique, foreign keys, conversions |
| Backfill twice, and stopped in the middle | One that isn't repeatable, or overwrites newer values |

`assets/tests/test_migrations.py` has the first three. It needs `TEST_ADMIN_URL`, for a **test** server: it makes and drops its own databases.

**A migration that changes or depends on data gets its own test:** upgrade to the revision before, insert rows as they are in production (nulls, duplicates, odd characters, the longest value, two tenants), upgrade, and check the rows. Make the rows up. Never copy production data into a test.

## The previous release on the new schema

Run the *old* tests against the *new* schema:

```bash
git worktree add ../previous "$PREVIOUS_RELEASE"     # the tag that's in production
alembic upgrade head                                  # this branch's migrations
(cd ../previous && make test-integration-no-migrate)  # ADAPT: its tests, without its own migrations
```

If a failure is intended, you've found a contract step that came too early. Wait until the release that stopped using it is the oldest one you'd roll back to.

## Size

Whether it's fast enough shows only on a table of production's size. Fill a test table with made-up rows (`generate_series`), run the migration, and at the same time run a loop that reads and writes. Record the longest wait of that loop, not only the duration of the migration.

## In CI

```yaml
- uses: actions/checkout@<commit-sha> # vX
  with:
    fetch-depth: 0 # check_migrations.py compares with the base branch
- run: python scripts/check_migrations.py --base "origin/$BASE"
  env:
    BASE: ${{ github.base_ref || 'main' }} # base_ref is empty in a merge queue
- run: pytest tests/test_migrations.py # with a Postgres service, and TEST_ADMIN_URL
```

Run these when a migration, a model or the lock file changed (`sandhata-ci-efficiency`). Pin `squawk-cli` with the other development tools: a new version brings new rules.

**To accept a finding:**

- From squawk: write the statement as SQL, with the reason and `squawk-ignore <rule>` above it (example in `assets/squawk.toml`). `op.drop_column` and the like can't carry the comment. This also goes for safe steps that it can't tell from unsafe ones: `varchar` to `text`, or dropping `not null` before a column goes.
- "Its row locks last": put `op.execute("-- rows: 12, a lookup table")` before the update.
- "This stops reads or writes": put `op.execute("-- blocks: why that's fine")` before it.

With `psycopg2`, a comment can't be run by itself ("can't execute an empty query"). Put the note in the first line of the SQL instead.

Don't switch a rule off for everyone. The check reads SQL as text, so a function that a migration *calls* isn't seen. That stays the reviewer's job.
