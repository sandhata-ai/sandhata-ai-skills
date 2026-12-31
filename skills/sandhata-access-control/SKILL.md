---
name: sandhata-access-control
description: >-
  Sandhata's standard for tenancy and access control: who may see or change
  what, in which tenant, and how to prove it. Use when working on, or answering
  any question about, tenants, organisations or workspaces, roles and
  permissions, admin or support access, sign-in, sessions, tokens, API keys,
  invitations or row-level security; when adding or changing an endpoint, job,
  export, search, cache or file store that serves more than one customer; when
  someone can see or do too much, or gets 401, 403 or 404 when they shouldn't;
  when removing or suspending a user or customer; or to check whether one
  customer can reach another's data. Load it before reading the code or
  answering, also for a small change or a quick question, and load the skill for
  the language as well. Not for cloud IAM, network rules or secret storage, for
  protecting client data while using AI tools (use sandhata-secure-ai-usage), or
  for reviewing a PR (use sandhata-code-review).
model: opus
effort: high
metadata:
  owner: ai-practice
  version: 0.1.2
  status: draft
  model-tier: advanced
  adoption: optional
---

# Tenancy and access control

**The rule:** take the caller's identity and tenant from a session you checked, never from the request; refuse by default; enforce it in the database as well as in the code; and prove each refusal with a test.

A mistake here shows one customer another customer's data. It looks like working code, passes the happy-path tests, and is usually found by the customer.

## Model

This skill's tier is **advanced** (`docs/model-policy.md` in the skills repo): Claude Opus or Fable, or the organisation's most capable OpenAI model. Claude Code switches by itself. On a lower-tier model, say so at the start, recommend switching, and carry on only if the user agrees or the change is as small as one more route that uses the existing check.

## Rule zero: the repository wins

Find out how the repo does this today: how a caller is identified, where the tenant comes from, the shared scope or permission check, the list of roles, and the tests. **Use the shared check.** A second, local way of checking is how routes come to disagree. If there's no shared check, or it's wrong, say so and propose one, rather than adding another variant.

## Four questions for every entry point

Every route, WebSocket, webhook, job, export, admin screen and AI tool call answers all four, on the server, on every request:

1. **Who is calling?** A session, key or signature that was checked just now. If not: 401.
2. **Are they still allowed in?** The user, the membership and the tenant are all active *now*, not when the token was issued. If not: 401.
3. **May this role do this?** One named permission, such as `invoices.refund`. If not: 403.
4. **Is this record theirs?** Loaded within their tenant, and within their own part of it if the rule says so. If not: 404, the same as a record that doesn't exist.

Hiding a button, checking in the web proxy, and an ID that's hard to guess answer none of them.

## Rules

1. **The tenant comes from the session.** A tenant ID in the path, query, body, header or a cookie is only a *choice* between tenants the caller belongs to: check it against their memberships, and refuse anything else. Don't offer such a parameter and then ignore it.
2. **Refuse by default.** A route without a check doesn't start or doesn't pass CI. Public routes are on a short list, each with its reason.
3. **Scope the query, not the result.** Load with the tenant in the `where`, in the same query that reads or changes the row. Don't load by ID and compare afterwards.
4. **Two layers.** The application scopes every query, and the database refuses a query that forgets (row-level security). Use a database login that the policies bind.
5. **Check every ID in the request, not only the one in the path.** Attaching a record to another ("assign this agent to this user", "this invoice for this customer") needs *both* in the caller's tenant. Put the tenant in the foreign key.
6. **Ask for a permission, never a role name.** `if role == "admin"` spreads through the code and breaks with the next role. One table maps roles to permissions.
7. **Nobody hands out more than they have.** This covers inviting, changing roles, creating API keys and impersonating. An API key can't create keys or weaken security settings.
8. **Losing access counts from the next request.** After a demotion, a removal, a password change or a suspended tenant, old sessions, keys and open sockets stop working.
9. **Say nothing about other tenants.** Not in a 403 instead of a 404, "already in use", a count, a sort order or an error text. The same goes for "no account with this address".
10. **Staff access is a separate path:** its own roles, a named tenant, a reason, a time limit, and an audit record the tenant can see. Never a flag that skips the checks.
11. **Checks live in code, never in a prompt.** An AI tool runs with the permissions of the person it acts for, and its arguments are untrusted input.
12. **A check can't be switched off** by a setting, an environment or "warn only" mode, and a missing key or secret stops the app from starting.

## Workflow

1. **Orient.** Apply rule zero. For a new system, choose the isolation model first (`references/tenancy.md`), and record it with `sandhata-solution-design`.
2. **Write the access table** before the code, and show it to the user when a rule isn't given. Don't invent who may do what: ask.

   | Entry point | Permission | Viewer | Clerk | Admin | Other tenant |
   |---|---|---|---|---|---|
   | `GET /invoices/{id}` | `invoices.read` | yes | yes | yes | 404 |
   | `POST /invoices/{id}/refund` | `invoices.refund` | 403 | 403 | yes | 404 |

3. **Write the refusals as tests first:** signed out, wrong role, other tenant, other tenant's ID in the body. See each one fail.
4. **Implement** with the shared check and a tenant-scoped transaction.
5. **Follow the data out.** For each table you touched, look at its caches, search index, files, exports, queues, logs, notifications and AI tools (`references/tenancy.md`).
6. **Prove it.** Run the tests and the database check. Take each check out once, and see a test fail.
7. **Independent review before push,** with `sandhata-review-before-push`. Name the access rules in the PR.

### Templates

| Copy | For |
|---|---|
| `assets/postgres/tenancy.sql` | Tables, roles and policies to copy into migrations |
| `assets/postgres/check_access.sql` | A check for CI, for an app in any language: fails when the service's login could get round the policies |
| `assets/python/access.py` | FastAPI: session lookup, `Allow("invoices.read")`, a tenant-scoped transaction |
| `assets/python/tests/test_access.py` | Every route, signed out, in every role and from another tenant. Fails when a route is added without a check |

Adapt every line marked `ADAPT`. In another language or framework keep the same parts: one principal, one permission table, one scoped transaction, one list of routes in the tests.

### Looking for gaps in an existing system

When asked "can customers see each other's data?" or "is this safe?":

1. List **every** entry point from the code, not from the documentation, and answer the four questions for each, with `file:line`.
2. Run `check_access.sql` against a migrated **test** database.
3. Try the attacks in `references/testing-access.md`, on a local or throwaway system with two synthetic tenants. Never against production or with real accounts.
4. Report what you proved, what you only read, and what you didn't look at. "I found nothing" isn't "it's safe".

**If data has already leaked,** or may have, stop and tell the user at once. That's an incident with legal deadlines. Keep the logs, don't look at more data than you need, and don't put details in a public issue.

## Definition of done

- [ ] Every entry point in the change answers the four questions, through the shared check
- [ ] The access table is in the PR or the docs, and someone who owns the rules agreed to it
- [ ] Tests: signed out, each role, another tenant (path **and** body), and nothing changed after a refusal
- [ ] Suspended tenant, removed user and lower role take effect on the next request
- [ ] New tables: tenant column, policy enabled and forced, tenant in foreign keys and unique indexes
- [ ] The database check passes with the service's own login
- [ ] Caches, files, search, queues, exports and logs that hold the data are scoped too
- [ ] Independent pre-push review is clean and recorded in the PR

## Output contract

```
Access: POST /invoices/{id}/refund needs invoices.refund (admin only)
Refused, and tested: signed out 401 · viewer, clerk 403 · other tenant 404 · nothing changed
Seen to fail: all 4, by removing the permission check and then the policy
Database check: passed, login `app`
Not covered: the nightly export still runs as the owner; it needs its own change
```

## References: read when needed

- `references/tenancy.md`: when choosing an isolation model, or for **caches, files, search, queues, jobs, exports, AI tools, staff access and leaving customers**
- `references/roles-and-permissions.md`: when adding or changing **roles, permissions, invitations, API keys** or field-level rules
- `references/sessions-and-tokens.md`: when working on **sign-in, sessions, JWTs, sockets, webhooks**, password reset or MFA
- `references/postgres-rls.md`: before writing or debugging **row-level security**
- `references/testing-access.md`: when writing the tests or **looking for gaps**
- `references/sources.md`: where the advice comes from
