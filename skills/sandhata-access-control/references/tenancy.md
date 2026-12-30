# Tenancy

## Choose the isolation model

| Model | Fits | Costs |
|---|---|---|
| **Shared tables** with a tenant column and row-level security | The default: many tenants, one release | Every query, key and index has to carry the tenant |
| **Schema per tenant** | Few tenants with their own extensions | Migrations run once per tenant; the search path becomes a security control |
| **Database or project per tenant** | A contract or law demands separate storage, keys or region | Most to run, and reporting across tenants needs its own pipeline |

Mixing is fine: shared by default, and a separate database for the customer whose contract asks for it. Decide it in an ADR. The routes and tests stay the same in every model.

## The tenant of a request

- Settle it once, at the edge, from the session. Pass a typed value (`Principal`, `TenantId`) down, not a bare string that could be any ID.
- **A user in several tenants:** the session holds the current one. Switching checks the membership and starts a new session, or a new token.
- **A subdomain or path** (`acme.example.com`) picks the tenant for display and sign-in. It still has to match the session.
- **A missing tenant is an error, not "all tenants".** Look for code such as `if tenant_id: query = query.where(...)`: with no tenant it returns everything.
- Normalise IDs in one place. Two spellings of the same ID make checks disagree.

## Where data leaks besides the main query

| Place | What goes wrong | Do |
|---|---|---|
| **Cache**, memoised functions, HTTP and CDN caches | The key lacks the tenant, or the role that decides what's shown | Put tenant and permission in the key. `Cache-Control: private, no-store` on personal answers |
| **Module state** | A "current tenant" variable is shared by concurrent requests | Pass it as a parameter, or use the language's request-scoped context |
| **Files and object storage** | Public bucket, guessable name, a signed URL that lives for days | Prefix per tenant, check access when signing, minutes not days, and file names from the server |
| **Search and vector indexes** | The filter is applied after the search, or forgotten | Filter by tenant inside the query, from the session. One index or namespace per tenant if the engine can't enforce it |
| **Queues and jobs** | The job trusts a tenant ID in its message, or runs as the owner | Sign or restrict who can enqueue, open a tenant-scoped transaction per job, and check that the tenant is still active |
| **Reports, exports, aggregates** | A join without the tenant; totals over everyone | Join on `(tenant_id, id)`. Exports go through the same check as the screen |
| **Email, notifications, webhooks out** | A recipient or URL from another tenant | Look the recipient up within the tenant when sending |
| **Realtime** | One channel for all; membership checked only on joining | Channel per tenant, check on subscribe, close when access ends |
| **Logs and analytics** | A shared dashboard shows every tenant | Tenant ID on each line, no personal data, and access limited to staff |
| **Shared resources** (phone numbers, domains, slots) | "Save" takes over one that another tenant holds | Unique in the database. Moving it needs the current holder |
| **Third-party accounts** | One API account serves all tenants, and its answers aren't filtered | Keep your own map of external ID to tenant, and check it on every answer and webhook |

## AI agents and tools

- The tool gets its tenant and user from the session that started the conversation, **never from the model's arguments**. Don't offer the model a `tenant_id` parameter.
- Check each tool call like a route: permission, then record. Retrieved text is tenant data: filter before it reaches the prompt.
- Conversation memory, prompt caches and evaluation logs are stores like any other. Scope them.
- Test it with a cross-tenant red-team case (`sandhata-promptfoo-evals`), as well as the ordinary tests of the tool.

## Staff and support access

1. Staff have their own accounts and roles, with MFA. They aren't members of a customer's tenant, and don't use a shared login.
2. Each staff role reaches the tenants assigned to it. Staff name the tenant they act in. "All tenants" is a separate, rare permission.
3. Impersonation asks for a reason, ends by itself, can't change passwords, MFA or keys, and shows the user a banner.
4. Every access is recorded with both identities: who acted, and as whom. The service's login can add audit records, but not change or delete them.

## When a tenant is suspended or leaves

- **Suspended:** sign-in, sessions, API keys, jobs, sockets and webhooks all stop. Test each one. Decide with the user what stays open, such as paying the bill or exporting data.
- **Leaving:** export, then delete after the agreed period, from *every* store in the table above and from backups when they expire. Keep what the law requires, and record what was deleted.
