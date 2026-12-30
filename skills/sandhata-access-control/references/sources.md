# Sources

All the text and code here is original. We didn't copy text from the sources.

## Our own standards and experience
The hardening checklist in `sandhata-code-review` and the design checklist in `sandhata-solution-design` supplied the tenancy, sign-in and webhook rules. **Keep them in step:** if a rule changes there, change it here. Experience with multi-tenant applications supplied the emphasis.

## Published skills consulted

| Skill | Licence | Influence |
|---|---|---|
| supabase/agent-skills (`supabase-postgres-best-practices`) | MIT | `force`, wrapping the lookup in a `select`, indexes for policies, fixed search path |
| sickn33/antigravity-awesome-skills (`saas-multi-tenant`) | CC BY 4.0 (the skill's text) | Checked that this skill covers the same ground |

**Where we differ:** foreign keys and unique indexes carry the tenant, because policies don't cover them; the service's setup is checked by a script in CI; sessions are looked up on each request; and the routes are compared with a hand-written list.

## Standards and documentation
- OWASP cheat sheets on authorisation, multi-tenant security and session management (CC BY-SA 4.0), and the OWASP API Security Top 10 2023: API1 (records), API3 (fields) and API5 (functions)
- PostgreSQL documentation: row security policies, `CREATE POLICY`, `CREATE VIEW`
- PgBouncer: features by pooling mode
- RFC 8725 on JSON Web Tokens. A revision is in draft (`draft-ietf-oauth-rfc8725bis`)
- RFC 9700 on OAuth 2.0 security, and the PyJWT documentation

## Checked by running
The templates were run in December 2026 with Postgres 18, FastAPI 0.170 and psycopg 3.3, on a small sample app and on copies of it with planted bugs: a route without a check, a weakened permission, an unchecked WebSocket, a mounted app, policies switched off, a superuser login, a foreign key without the tenant, another tenant's ID accepted in the body, and a session lookup that ignored role changes and suspensions. Each was caught. The database check was run against 31 planted weaknesses, and on the good schema, on Postgres 16 to 19. The advice on single sign-on, file stores, search, queues and staff access comes from the sources and from practice, and wasn't tried here.
