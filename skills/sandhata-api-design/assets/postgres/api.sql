-- Tables for safe repeats and webhooks, for Postgres 15 or later. A pattern to copy into your
-- migrations, not to run as is. If you use sandhata-access-control, use its access.current_tenant()
-- here. Three logins that own nothing, and have no superuser or bypassrls:
--   app      serves requests, and sees one tenant at a time
--   worker   runs the webhook jobs. With `grant app to worker;` the policies for `app` count for it as
--            well, so that its handlers can change a tenant's data after setting app.tenant_id
--   cleanup  deletes old rows, once a day

create function current_tenant() returns uuid
  language sql stable
  return nullif(current_setting('app.tenant_id', true), '')::uuid;

-- 1. Requests that must take effect once ---------------------------------------------------------

create table idempotency_keys (
  tenant_id uuid not null default current_tenant(),
  caller text not null, -- user or API key: one caller never gets another one's answer
  operation text not null,
  key text not null,
  fingerprint bytea not null,
  status smallint not null,
  body bytea not null, -- can hold personal data, so delete rows on time
  location text,
  created_at timestamptz not null default now(),
  primary key (tenant_id, caller, operation, key)
);
create index idempotency_keys_created_at on idempotency_keys (created_at);

-- 2. Webhooks that we send -----------------------------------------------------------------------

-- The signing secrets aren't here. They're in the secret manager, or encrypted with its key.
create table webhook_endpoints (
  tenant_id uuid not null default current_tenant(),
  id uuid not null default gen_random_uuid(),
  url text not null check (url like 'https://%'),
  event_types text[] not null,
  disabled_at timestamptz,
  disabled_reason text,
  primary key (tenant_id, id)
);

-- One row for each endpoint and event, written in the same transaction as the change it reports.
create table webhook_deliveries (
  tenant_id uuid not null default current_tenant(),
  id uuid not null default gen_random_uuid(),
  endpoint_id uuid not null,
  message_id text not null, -- the same on every attempt, so that the receiver can drop repeats
  body text not null, -- the exact text that is signed and sent
  created_at timestamptz not null default now(),
  attempts integer not null default 0,
  next_attempt_at timestamptz default now(), -- null: delivered, or given up
  claimed_until timestamptz, -- a worker is sending it. If that worker dies, others take over after this
  delivered_at timestamptz,
  last_status smallint,
  last_error text,
  primary key (tenant_id, id),
  foreign key (tenant_id, endpoint_id) references webhook_endpoints on delete cascade
);
create index webhook_deliveries_due on webhook_deliveries (tenant_id, endpoint_id, next_attempt_at)
  where next_attempt_at is not null;
create index webhook_deliveries_claimed on webhook_deliveries (claimed_until)
  where claimed_until is not null;
create index webhook_deliveries_endpoint on webhook_deliveries (tenant_id, endpoint_id, delivered_at);

-- However an endpoint is switched off, what still waits for it is given up. Otherwise those rows are
-- never sent or deleted, and switching it on again sends events that are months old.
create function drop_waiting_deliveries() returns trigger language plpgsql as $$
begin
  -- What an open transaction is still writing isn't seen here. The worker gives that up a minute later.
  update webhook_deliveries
  set next_attempt_at = null, last_error = 'The endpoint was switched off'
  where tenant_id = new.tenant_id and endpoint_id = new.id and next_attempt_at is not null;
  return null;
end $$;
create trigger webhook_endpoints_off after update of disabled_at on webhook_endpoints
  for each row when (old.disabled_at is null and new.disabled_at is not null)
  execute function drop_waiting_deliveries();

-- 3. Webhooks that we receive --------------------------------------------------------------------

create table webhook_inbox (
  source text not null,
  event_id text not null,
  body bytea not null,
  received_at timestamptz not null default now(),
  attempts integer not null default 0,
  next_attempt_at timestamptz default now(), -- null: processed, or given up
  processed_at timestamptz,
  last_error text,
  primary key (source, event_id)
);
create index webhook_inbox_due on webhook_inbox (next_attempt_at) where next_attempt_at is not null;
comment on table webhook_inbox is
  'access-check: the tenant is not known until the event is processed; app can only insert';

-- 4. Who may do what -----------------------------------------------------------------------------

alter table idempotency_keys enable row level security;
alter table idempotency_keys force row level security;
create policy tenant on idempotency_keys to app
  using (tenant_id = (select current_tenant())) with check (tenant_id = (select current_tenant()));

alter table webhook_endpoints enable row level security;
alter table webhook_endpoints force row level security;
create policy tenant on webhook_endpoints to app
  using (tenant_id = (select current_tenant())) with check (tenant_id = (select current_tenant()));
create policy worker on webhook_endpoints to worker using (true) with check (true);

alter table webhook_deliveries enable row level security;
alter table webhook_deliveries force row level security;
create policy tenant on webhook_deliveries to app
  using (tenant_id = (select current_tenant())) with check (tenant_id = (select current_tenant()));
create policy worker on webhook_deliveries to worker using (true) with check (true);

grant select, insert on idempotency_keys to app;
grant select, insert, update, delete on webhook_endpoints to app;
grant select, insert, update (next_attempt_at, last_error) on webhook_deliveries to app;
grant insert on webhook_inbox to app;
grant select, update on webhook_endpoints, webhook_deliveries, webhook_inbox to worker;

-- 5. Deleting old rows ---------------------------------------------------------------------------
-- A daily job signs in as `cleanup` and runs the three deletes below. The policies already limit it to
-- old rows. The owner can't do this: row-level security is forced, so it would delete nothing.
--   delete from idempotency_keys;
--   delete from webhook_deliveries;
--   delete from webhook_inbox where received_at < now() - interval '30 days' and processed_at is not null
--     or received_at < now() - interval '90 days';

create policy cleanup on idempotency_keys to cleanup -- ADAPT: longer than any client repeats
  using (created_at < now() - interval '7 days');
create policy cleanup on webhook_deliveries to cleanup
  using (next_attempt_at is null and created_at < now() - interval '30 days'
    or created_at < now() - interval '90 days');
grant select, delete on idempotency_keys, webhook_deliveries, webhook_inbox to cleanup;
