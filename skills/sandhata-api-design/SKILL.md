---
name: sandhata-api-design
description: >-
  Sandhata's standard for HTTP APIs and webhooks: contracts that clients can
  rely on, and calls that are safe to repeat. Use when working on, or answering
  any question about, an endpoint, REST API, OpenAPI or Swagger file: adding or
  changing one, its fields, status codes, errors, paging, filters, limits or
  versions; whether a change breaks clients or an app, or how to retire an
  endpoint; when something happened twice (a double charge, a duplicate order)
  or a retry must be safe; sending webhooks to customers, or receiving them from
  a provider like Stripe: signatures, retries, missed or repeated
  events; or calling another company's API: timeouts, retries, rate limits. Load
  it before reading the code or answering, also for a small change or a quick
  question, and load the skill for the language as well. Not for who may call
  what (use sandhata-access-control), a design doc or ADR (use
  sandhata-solution-design), testing an existing API (use
  sandhata-test-automation), or reviewing a PR (use sandhata-code-review).
model: opus
effort: high
metadata:
  owner: ai-practice
  version: 0.2.0
  status: draft
  model-tier: advanced
  adoption: optional
---

# APIs and webhooks

**The rule:** what a client can see is a promise, and every call can arrive twice.

You can fix code tomorrow. You can't fix the client that was built on yesterday's answer, or take back the second payment.

## Model

This skill's tier is **advanced** (`docs/model-policy.md` in the skills repo): Claude Opus or Fable, or the organisation's most capable OpenAI model. Claude Code switches by itself. On a lower-tier model, say so at the start, recommend switching, and carry on only if the user agrees or the change is as small as one new optional field.

## Rule zero: the repository wins

Read two or three existing endpoints before you write one, and find the OpenAPI file, the error shape, the paging style and who the clients are. **An API that's the same everywhere beats a better idea in one endpoint.** If the house style is weak, follow it in this change and propose the improvement as its own. Three things aren't style, so say something about them at once: a missing access check, a webhook without a signature check, and a payment that can happen twice.

## Never against someone else's system

Build and test against local servers and a provider's test mode. **Don't call a live provider, replay a real webhook, or register, change or remove a webhook endpoint in a real account** unless the user asked for that call by name. A replayed event can charge, ship or send again. Real payloads hold personal data: make up an example instead of pasting one.

## Rules

**The contract**

1. **Every repo that serves an HTTP API keeps its contract as a file:** `openapi.json` (OpenAPI 3.1, formerly Swagger), generated from the code, committed, and compared with the main branch in CI. A reviewer sees the contract change as a diff. No file yet? Use `references/openapi-setup.md`: as part of a new service, or as a task of its own in an existing one.
2. **Only add.** A new optional input or a new output field is safe. Removing, renaming, retyping, tightening or making something required breaks clients, and so does changing what a value means (`references/changing-an-api.md`).
3. **Lists have a limit from the first day,** a cursor, and an object around them. A list without one works until the largest customer opens it.
4. **One error shape:** `application/problem+json`, with a stable `type` for programs, a text for people and a request ID. No exception text, and no `200` with an error inside.
5. **Send values that survive the trip:** money as an integer in the smallest unit with its currency; times as UTC with an offset; IDs as strings. Say what's null and what's absent.

**Repeats**

6. **Every request that creates or changes something can be repeated safely.** `PUT` and `DELETE` are by design. `POST` takes an `Idempotency-Key`, stored in the same transaction as the change (`references/repeats.md`).
7. **A time-out isn't a failure.** You don't know whether it worked. Repeat it with the same key, or ask for the current state. Never send it again with a new key.
8. **Every call out has a time limit,** and a limited number of retries with growing, random waits: only for time-outs, `429` and `5xx`, only for what can be repeated, and in only one layer.

**Webhooks**

9. **Receiving: check, store, answer, then work.** Check the signature on the raw bytes, store the event by its ID, answer within a few seconds, and process it from the store.
10. **Expect events twice, late, in any order and not at all.** An event is a hint to look at the current state. Compare with the provider regularly, to find those that never came.
11. **Sending: through an outbox.** Write the event in the same transaction as the change. Sending from inside the request loses events, or reports changes that never happened.
12. **A customer's URL is hostile input.** HTTPS only, public addresses only, checked at the moment of connecting, no redirects, and a time limit on the whole attempt.

## Workflow

1. **Name the clients.** Our web app, a mobile app that people update late, customers' own code, a provider? That decides what counts as breaking, and for how long the old way must work. If you can't find out, assume code that you can't change, and say that you did.
2. **Write the contract first:** the path, the input, the answer, and each error a client could act on. Show an example of each (`references/http-api.md`).
3. **Ask the four awkward questions:** what if it arrives twice? What if two arrive together? What if the answer never gets there? What if there are a million rows?
4. **Settle access** with `sandhata-access-control`: who may call it, and for which tenant.
5. **Build it,** with the templates below where they fit.
6. **Test the contract, and what goes wrong:** the same key twice and at once, another tenant's ID, a cursor from another list, a wrong and an old signature, a server that's slow.
7. **Compare the contract** with `check_api.py`. Explain each finding that stays.
8. **Tell the clients:** what's new, what's going, by when.

**When something happened twice, or an event is missing,** read "Finding out what happened" in `references/repeats.md` or `references/webhooks.md` first. Don't send anything again until you know what arrived.

## Templates

Copy these into the repository, and change the lines marked `ADAPT`. They were run on Postgres 15, 16, 18 and 19. Copy the tests too: they show how each part is used.

| File | Copy to | What it does |
|---|---|---|
| `assets/python/problems.py` | `app/` | One error shape and a request ID for all of FastAPI, also in the OpenAPI file |
| `assets/python/idempotency.py` | `app/` | A request takes effect once, also when two arrive together |
| `assets/python/pages.py` | `app/` | Cursors that stay right while rows are added |
| `assets/python/webhooks_in.py` | `app/` | Checks, stores and answers; processes with retries |
| `assets/python/webhooks_out.py` | `app/` | Outbox, signatures, retries over three days, public addresses only |
| `assets/postgres/api.sql` | a migration | The tables for these, with tenant policies |
| `assets/python/tests/test_api_parts.py` | `tests/` | Tests for all of them, on a real Postgres and a local HTTPS server |
| `assets/scripts/check_api.py` | `scripts/` | House rules, and nothing that breaks clients (uses oasdiff) |
| `assets/openapi/` | your service | Small samples for TypeScript (Fastify), Go (huma) and Rust (axum) that generate the file and answer errors as documented |
| `assets/workflows/api.yml` | `.github/workflows/` | Runs that check on pull requests |

For the other parts in another language, keep the design and the tests, and use what the stack offers. For a few events to one known receiver, a queue is simpler than your own webhooks.

## Definition of done

- [ ] The OpenAPI file is committed, matches the code, and shows every error that a client can act on.
- [ ] `check_api.py` passes, and each exception has a reason.
- [ ] Every list has a limit with a maximum and a fixed order.
- [ ] Each request that changes something is tested twice in a row and twice at once.
- [ ] Errors have the one shape, and none shows internal text.
- [ ] Each call out has a time limit, and its retries end.
- [ ] Webhooks in: a wrong, an old and a repeated event are tested. Webhooks out: a private address, a slow server and a rolled-back change are tested.
- [ ] Clients know about anything that's going, with a date.

## Output contract

For a change: the contract first (method, path, an example of the request, the answer and the errors), whether it breaks anyone and why, how it behaves when repeated, then the code, and what you ran with its result. For a question: the answer first, then the client or the failure that decides it. Say clearly what you assumed about the clients, and what was only tested against a stand-in.

## References (read when needed)

- `references/http-api.md`: paths, methods, status codes, errors, lists, values, updates, long jobs, limits
- `references/openapi-setup.md`: getting an OpenAPI file from FastAPI, TypeScript, Go or Rust code, and what generated files get wrong
- `references/changing-an-api.md`: what breaks clients, versions, retiring something, the contract check
- `references/repeats.md`: idempotency keys, two at once, calling others, finding out why something happened twice
- `references/webhooks.md`: receiving and sending, signatures, order, rotation, finding a missing event
- `references/sources.md`: where these rules come from, and what was checked by running it
