-- Tenant isolation in Postgres 15 or later. A pattern to copy into your migrations, not to run as is.
-- Two roles: the owner runs migrations, and `app` is the login that the service uses. `app` owns
-- nothing, and has none of SUPERUSER, BYPASSRLS, CREATEROLE and REPLICATION.
--   create role app login password '<from the secret manager>' nosuperuser nobypassrls
--     nocreaterole noreplication;

-- 1. Who is calling ----------------------------------------------------------------------------

create schema access;
grant usage on schema access to app;

-- The tenant of this transaction, or null, and then the policies below match nothing. After a
-- pooled connection's first use an unset value reads as '' and not as null, hence nullif.
create function access.current_tenant() returns uuid
  language sql stable
  return nullif(current_setting('app.tenant_id', true), '')::uuid;

create table tenants (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  active boolean not null default true
);
create table users (
  id uuid primary key default gen_random_uuid(),
  email text not null,
  active boolean not null default true
);
create unique index users_email on users (lower(email));
create table memberships (
  tenant_id uuid not null references tenants,
  user_id uuid not null references users,
  role text not null check (role in ('viewer', 'clerk', 'admin')), -- ADAPT
  primary key (tenant_id, user_id)
);
create table sessions (
  token_hash bytea primary key, -- SHA-256 of a random 32-byte token, never the token itself
  tenant_id uuid not null,
  user_id uuid not null,
  expires_at timestamptz not null,
  -- Removing the membership ends its sessions.
  foreign key (tenant_id, user_id) references memberships on delete cascade
);

-- The tenant isn't known until the session has been looked up, so row-level security can't help
-- here. `app` gets no access to these four tables, only to this one question. It reads the role and
-- the three "is it still active" flags every time, so a change counts from the next request.
create function access.session(hash bytea)
  returns table (user_id uuid, tenant_id uuid, role text)
  language sql stable security definer set search_path = ''
  begin atomic
    select m.user_id, m.tenant_id, m.role
    from public.sessions s
    join public.memberships m on m.tenant_id = s.tenant_id and m.user_id = s.user_id
    join public.users u on u.id = m.user_id
    join public.tenants t on t.id = m.tenant_id
    where s.token_hash = hash and s.expires_at > now() and u.active and t.active;
  end;
revoke execute on function access.session from public;
grant execute on function access.session to app;
comment on function access.session is 'access-check: runs before the tenant is known';

-- 2. Every table with tenant data ----------------------------------------------------------------

create table customers (
  tenant_id uuid not null default access.current_tenant() references tenants,
  id uuid not null default gen_random_uuid(),
  name text not null,
  primary key (tenant_id, id)
);
create table invoices (
  tenant_id uuid not null default access.current_tenant() references tenants,
  id uuid not null default gen_random_uuid(),
  customer_id uuid not null,
  number text not null,
  amount integer not null check (amount > 0),
  refunded boolean not null default false,
  primary key (tenant_id, id),
  -- Foreign keys and unique indexes ignore row-level security. With the tenant in both, a row can't
  -- point at another tenant's customer, and an error can't reveal another tenant's invoice number.
  foreign key (tenant_id, customer_id) references customers,
  unique (tenant_id, number)
);

-- For each table: enable, FORCE (so that it binds the owner too), and one policy. `using` decides
-- which rows are visible, `with check` which may be written. The `(select …)` runs it once per
-- query and not once per row.
alter table customers enable row level security;
alter table customers force row level security;
create policy tenant on customers to app
  using (tenant_id = (select access.current_tenant()))
  with check (tenant_id = (select access.current_tenant()));
alter table invoices enable row level security;
alter table invoices force row level security;
create policy tenant on invoices to app
  using (tenant_id = (select access.current_tenant()))
  with check (tenant_id = (select access.current_tenant()));

-- Name the operations. Never `grant all`: TRUNCATE ignores row-level security.
grant select, insert on customers to app;
grant select, insert on invoices to app;
grant update (refunded) on invoices to app;
