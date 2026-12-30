# What each change does to a table in use (Postgres)

Three questions decide whether a statement is safe: **which lock** does it take, **how long** does it hold it (does it scan or rewrite the table?), and **what waits behind it**?

- **Access exclusive** (most forms of `alter table`, `drop`, `truncate`) stops reads and writes. That's fine for milliseconds.
- **Share row exclusive** (adding a foreign key, on *both* tables) and **share** (a plain `create index`) stop writes.
- **Share update exclusive** (`validate constraint`, `create index concurrently`) stops neither, only other schema changes.
- **A lock lasts until its transaction ends,** not its statement. A quick `alter` followed by something slow in the same transaction is slow.
- **Waiting is contagious.** An `alter` that waits behind one long query makes every later query wait behind it. Hence `lock_timeout`.

| Change | What it does | Do this |
|---|---|---|
| Add a nullable column | Instant | As it is |
| Add a column with a constant default, or `now()` | Instant: the default is stored once, so `now()` gives every old row the same time | As it is |
| Add a column with `gen_random_uuid()`, `clock_timestamp()`, identity, serial, or a stored generated value | **Rewrites the table** | Add it nullable, set the default for new rows, backfill |
| `set not null` | Scans under the strong lock | `set_not_null`: a valid check first, which spares the scan |
| Add a check | Scans under the strong lock | `add_constraint`: `not valid`, then `validate` |
| Add a foreign key | Scans, and stops writes to both tables | The same, and an index on the referencing column if parents are deleted or joined |
| Create an index | Stops writes until it's built | `create_index`: `concurrently` |
| Unique constraint | Builds its index under the strong lock | Unique index `concurrently`, then `add constraint … unique using index …` |
| Primary key | The same, and scans for nulls | The same, with the columns `not null` beforehand |
| Longer `varchar`, or `varchar` to `text` | Instant | As it is, in SQL with a `squawk-ignore` (`testing.md`) |
| Any other type change (`int` to `bigint`, shorter `varchar`) | **Rewrites the table and its indexes** | A new column (`rollout.md`) |
| Drop a column | Instant, and breaks code that still names it | Last step of a contract |
| Rename a column or table | Instant, and breaks the running release | Don't. See `rollout.md` |
| Drop an index | Strong lock, short | `drop_index`: `concurrently` |
| `alter type … add value` | Instant. The value can't be used in the same transaction | In an `autocommit_block` |
| Attach a partition | Scans the new partition, under its strong lock | First add a valid check that matches the bounds |
| `vacuum full`, `cluster` | **Rewrites under the strong lock** | From Postgres 19, `repack (concurrently)`: needs a primary key or replica identity, and room for a second copy |

From Postgres 18, a `not null` can itself be added `not valid` and validated later. The check used by `set_not_null` works on older versions as well.

An empty or new table needs none of this: create its indexes and constraints with it. Give it a `bigint` identity key: changing `int` later rewrites it. A **foreign key in a new table** still takes a lock on the table it points to, so it's short but not nothing.

## Indexes built concurrently

- They can't run in a transaction, so in Alembic they need an `autocommit_block`.
- They wait for every open transaction that wrote to the table, and then for **every older snapshot in the database, also of other tables**: a dump, a long report, a forgotten session. A `lock_timeout` applies to that wait too, and **giving up leaves an invalid index behind**, which costs writes and serves no reads. So allow this one a long wait.
- **`if not exists` sees the invalid index and reports success.** Drop it first, or check `pg_index.indisvalid`. `create_index` does.
- A failed *unique* index can still refuse duplicate writes until it's dropped.
- Partitioned tables: build on each partition `concurrently`, create the parent's index with `on only`, and attach them.

## Timeouts

| Setting | Use in migrations |
|---|---|
| `lock_timeout` | About 5 s. It counts the wait for each lock, not the work |
| `statement_timeout` | Not on index builds or `validate`: they take as long as they take. If your role has one, raise it for those |
| `idle_in_transaction_session_timeout` | Set it for the application's logins, so that a forgotten transaction can't hold up a migration |

Before a migration on a busy table, look for transactions older than a minute in `pg_stat_activity`. Those are what it'll wait for.

## Other databases

The rollout rules hold everywhere. The locks don't: MySQL commits after every schema statement, so nothing rolls back, and its online changes depend on the version and on `algorithm` and `lock`. SQLite rebuilds the table for most changes. Look it up in the manual of the version you run, and test it there.
