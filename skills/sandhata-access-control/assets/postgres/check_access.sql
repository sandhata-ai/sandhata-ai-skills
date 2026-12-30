-- Fails when the service's database login could reach another tenant's rows. Changes nothing.
-- Run it in CI after the migrations, against the migrated test database, as the owner:
--   psql -X -v ON_ERROR_STOP=1 -f check_access.sql "$TEST_DATABASE_URL"
-- It checks the setup and not the behaviour: a policy that names the tenant column without limiting
-- rows by it still passes, and so does a rewrite rule. Keep the tests with two tenants as well.
--
-- To accept a finding, say why in a comment on the object that it names:
--   comment on table countries is 'access-check: the same for every tenant';

begin read only;
set local access_check.app_role = 'app'; -- ADAPT: the service's login
set local access_check.tenant_column = 'tenant_id'; -- ADAPT

do $$
declare
  app constant name := current_setting('access_check.app_role');
  col constant name := current_setting('access_check.tenant_column');
  findings text;
begin
  if not exists (select from pg_roles where rolname = app) then
    raise exception 'access check: there is no role %', app;
  end if;

  with acts_as as ( -- the login, and every role it inherits from or can switch to
    select r.oid from pg_roles r
    where r.rolname = app
      or (pg_has_role(app, r.oid, 'member')
        and not (select rolsuper from pg_roles where rolname = app))
  ),
  ours as ( -- tables and views outside the system schemas and extensions
    select c.oid, c.oid::regclass::text as name, c.relkind as kind, c.reloptions as options,
      c.relowner, c.relrowsecurity, c.relforcerowsecurity,
      (select a.attnum from pg_attribute a
        where a.attrelid = c.oid and a.attname = col and not a.attisdropped) as tenant,
      coalesce(obj_description(c.oid, 'pg_class'), '') ~ 'access-check: \S' as accepted,
      exists (select from acts_as a
        where has_table_privilege(a.oid, c.oid, 'select, insert, update, delete, truncate')
          or has_any_column_privilege(a.oid, c.oid, 'select, insert, update')) as reachable
    from pg_class c
    join pg_namespace n on n.oid = c.relnamespace
    where c.relkind in ('r', 'p', 'v', 'm', 'f')
      and n.nspname !~ '^pg_' and n.nspname <> 'information_schema'
      and not exists (select from pg_depend d
        where d.classid = 'pg_class'::regclass and d.objid = c.oid and d.deptype = 'e')
  ),
  tables as (select * from ours where kind in ('r', 'p') and reachable),
  found (problem) as (
    -- The login itself
    select format('role %s has %s, which gets round policies', app, what)
    from pg_roles r, lateral (values
      ('SUPERUSER', r.rolsuper), ('BYPASSRLS', r.rolbypassrls),
      ('CREATEROLE', r.rolcreaterole), ('REPLICATION', r.rolreplication)
    ) as v (what, bad)
    where r.rolname = app and bad
    union all
    select format('role %s is a member of %s, which gets round policies or owns tables', app, r.rolname)
    from pg_roles r
    where r.rolname <> app and r.oid in (select oid from acts_as)
      and (r.rolsuper or r.rolbypassrls or r.rolcreaterole or r.rolreplication
        or r.rolname in ('pg_execute_server_program', 'pg_read_server_files', 'pg_write_server_files')
        or exists (select from ours where relowner = r.oid))
    union all
    select format('%s is owned by %s, which can switch its policies off', name, app)
    from ours where pg_get_userbyid(relowner) = app

    -- Tables
    union all
    select 'no table with a ' || col || ' column is reachable, so nothing was checked'
    where not exists (select from tables where tenant is not null)
    union all
    select format('%s has no %s column', name, col)
    from tables where tenant is null and not accepted
    union all
    select format('%s: row-level security isn''t both enabled and forced', name)
    from tables where tenant is not null and not (relrowsecurity and relforcerowsecurity)
    union all
    select format('%s: %s may TRUNCATE it, which ignores the policies', name, app)
    from tables t
    where exists (select from acts_as a where has_table_privilege(a.oid, t.oid, 'truncate'))
    union all
    select format('%s: policy %s doesn''t compare %s', t.name, p.polname, col)
    from tables t join pg_policy p on p.polrelid = t.oid
    where t.tenant is not null and p.polpermissive
      and exists (select from unnest(p.polroles) as x (role)
        where x.role = 0 or x.role in (select oid from acts_as))
      and exists (
        select from (values
          (p.polcmd <> 'a', pg_get_expr(p.polqual, p.polrelid)),
          (p.polcmd in ('*', 'a', 'w'),
            pg_get_expr(coalesce(p.polwithcheck, p.polqual), p.polrelid))
        ) as e (used, expression)
        where used -- without the text in quotes, such as the name of the setting
          and regexp_replace(coalesce(expression, ''), '''[^'']*''', '', 'g') !~ ('\m' || col || '\M'))

    -- Constraints, which ignore row-level security
    union all
    select format('%s: foreign key %s doesn''t include %s, so it can point at another tenant''s row',
      t.name, k.conname, col)
    from tables t
    join pg_constraint k on k.conrelid = t.oid and k.contype = 'f'
    join ours parent on parent.oid = k.confrelid
    where t.tenant is not null and not parent.accepted
      and k.conkey <> array[t.tenant] -- the reference to the tenant itself
      and not exists (select from unnest(k.conkey, k.confkey) as pair (child, target)
        where child = t.tenant and target = parent.tenant)
      and coalesce(obj_description(k.oid, 'pg_constraint'), '') !~ 'access-check: \S'
    union all
    select format('%s: unique or exclusion index %s doesn''t include %s, so an error reveals other tenants'' values',
      t.name, i.indexrelid::regclass, col)
    from tables t join pg_index i on i.indrelid = t.oid and (i.indisunique or i.indisexclusion)
    where t.tenant is not null
      and not t.tenant = any ((i.indkey::int2[])[0:i.indnkeyatts - 1]) -- not the INCLUDE columns
      and exists (select from pg_attribute a -- random uuids can't be guessed
        where a.attrelid = i.indexrelid and a.attnum <= i.indnkeyatts
          and a.atttypid <> 'uuid'::regtype)
      and coalesce(obj_description(i.indexrelid, 'pg_class'), '') !~ 'access-check: \S'

    -- Ways round the policies
    union all
    select format('view %s runs with its owner''s rights: set security_invoker = true', name)
    from ours where kind = 'v' and reachable and not accepted
      and not coalesce((select lower(o.option_value) in ('true', 'on', 'yes', '1')
        from pg_options_to_table(options) o where o.option_name = 'security_invoker'), false)
    union all
    select format('%s is a %s, which can''t have policies', name,
      case kind when 'm' then 'materialised view' else 'foreign table' end)
    from ours where kind in ('m', 'f') and reachable and not accepted
    union all
    select format('function %s is SECURITY DEFINER%s', f.oid::regprocedure, case
      when safe_path then ', and nothing says why' else ' without a fixed search_path' end)
    from pg_proc f
    join pg_namespace n on n.oid = f.pronamespace,
    lateral (select exists (
      select from unnest(f.proconfig) as s (setting) where setting like 'search_path=%') as safe_path) as s
    where f.prosecdef and n.nspname !~ '^pg_' and n.nspname <> 'information_schema'
      and (exists (select from acts_as a where has_function_privilege(a.oid, f.oid, 'execute'))
        or exists (select from pg_trigger g join ours t on t.oid = g.tgrelid -- needs no grant
          where g.tgfoid = f.oid and not g.tgisinternal))
      and not exists (select from pg_depend d
        where d.classid = 'pg_proc'::regclass and d.objid = f.oid and d.deptype = 'e')
      and not (safe_path and coalesce(obj_description(f.oid, 'pg_proc'), '') ~ 'access-check: \S')
  )
  select string_agg('  - ' || problem, e'\n' order by problem) into findings from found;

  if findings is not null then
    raise exception e'access check failed:\n%', findings;
  end if;
  raise notice 'access check passed';
end $$;
rollback;
