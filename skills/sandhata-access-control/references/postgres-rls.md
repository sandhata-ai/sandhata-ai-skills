# Row-level security in Postgres

A second layer. The application still scopes its queries and checks permissions, because policies know the tenant and not the action. Start from `assets/postgres/tenancy.sql`, and run `assets/postgres/check_access.sql` in CI. It needs Postgres 15 or later, for `security_invoker`.

## Set up

1. **Two logins.** The owner runs migrations. The service signs in as a role that owns nothing and has none of `SUPERUSER`, `BYPASSRLS`, `CREATEROLE`, `REPLICATION` or the server-file roles such as `pg_execute_server_program`. **Superusers and `BYPASSRLS` roles skip every policy, silently,** and the default login of many hosted databases is one of them or owns the tables.
2. **`enable` and `force`** on each table with tenant data. Without `force`, the owner isn't bound.
3. **One policy with `using` and `with check`.** `using` hides rows. `with check` refuses writes. Left out, `using` applies to both, and an `insert` policy without it refuses every row. The mistake to look for is `with check (true)`, which lets a caller write into any tenant.
4. **The tenant is in every key:** `primary key (tenant_id, id)`, `foreign key (tenant_id, customer_id)` and `unique (tenant_id, number)`. Foreign keys and unique indexes **ignore policies**.
5. **Grant what's needed** per table, and per column for updates. Never `all`: `truncate` ignores policies.

## Set the tenant per transaction

```sql
begin;
select set_config('app.tenant_id', $1, true); -- true: only for this transaction
-- queries
commit;
```

- **Never a plain `set`, or `false`.** On a pooled connection it stays for the next request, which may be another tenant's. The same happens behind PgBouncer in transaction mode: a plain `set` seems to work, and stays on a server connection that other clients share.
- **It must be the outermost transaction.** Inside one that's already open, `begin` or a "transaction" helper only makes a savepoint, and the tenant stays set until the outer one ends.
- One place in the code does this (`tenant_transaction`). Handlers don't get a bare connection.
- With no tenant set, the policies match nothing. An empty result where you expected rows usually means this. An `insert` fails with "violates row-level security policy".
- Anyone who can run SQL as the service can set another tenant. So policies protect against a forgotten `where`, not against SQL injection. Use parameters.

## Ways round it

| Way | Do |
|---|---|
| A **view** runs with its owner's rights | `with (security_invoker = true)` |
| A **materialised view** or foreign table can't have policies | Don't grant it. Offer a function or table that filters |
| A **`security definer` function** runs as its owner | Only when needed, with `set search_path = ''`, `revoke … from public`, and the tenant check inside |
| A second permissive **policy** | Policies are combined with OR, so the widest wins. For a rule that must always hold, use `as restrictive` |
| A **partition** queried directly | The parent's policies don't apply. Don't grant partitions |
| A **trigger** with a `security definer` function, or a rewrite rule | Runs with its owner's rights, without any grant to the service. Set the tenant from the row, or avoid it |
| Logical replication, dumps, change streams | They carry every tenant. Protect them like the whole database |

## Speed

- Compare with `(select access.current_tenant())`. The brackets make it run once per query, not once per row.
- The tenant comes first in the indexes that serve tenant queries.
- Keep policies to a comparison with a column of the same row. A policy that looks up another table is slow, and under concurrent changes it can judge by old data.
- Check `explain (analyze)` as the service's login, with a tenant set. As a superuser you see a different plan.

## Adding it to a live system

1. Add the tenant column, fill it, and make it `not null`. Add the composite keys. Create indexes with `concurrently`, and constraints as `not valid` before validating them.
2. Move every code path to the scoped transaction, and **log queries that run without a tenant** until there are none.
3. Create the policies and the new login. Run the whole test suite with that login.
4. Switch the service to the new login. That's the moment it takes effect, so do it per service, with a way back.
5. Then `force`, and move the migrations to the owner login.

**Later migrations: with `force`, the owner sees no rows either, and nothing tells you.**

- An `update` reports success on 0 rows.
- **Adding or validating a foreign key reports success without checking the existing rows,** so a row that points at another tenant's record stays, under a constraint marked valid.

Start each migration with `set row_security = off`. That doesn't get round the policies: it turns silent filtering into an error. Then run the ones that need the rows with a separate migration role that has `BYPASSRLS` and is a member of the owner. Don't give `BYPASSRLS` to the owner itself. Do the same for dumps. For everything else about changing a live database, use `sandhata-db-migrations`.

## Other databases

Without row-level security, make the scoped repository the only way to the tables, test every query with two tenants, and give demanding tenants their own database.
