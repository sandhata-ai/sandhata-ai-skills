# Design review checklist

Use this to review a design (yours or someone else's) before anyone builds it. It mirrors the areas of `sandhata-code-review/references/hardening-checklist.md`: a design that answers these questions avoids the findings that would block its PRs later.

Mark each item **answered**, **not applicable (with a reason)** or **open**. An open BLOCKER item means the design isn't ready to build.

## Problem and scope
- [BLOCKER] The problem, goals and non-goals are written down, and someone outside the team could tell what success looks like.
- [MAJOR] At least two real options were considered (including "do nothing" or "buy, not build" where it applies), with trade-offs stated.
- [MAJOR] Assumptions and constraints are explicit. Each one says what changes if it turns out false.

## 1. Secrets and configuration
- [BLOCKER] Every secret is named, with where it lives (secret manager), who can read it and how it rotates. None in code, images, prompts or client apps.
- [BLOCKER] Required secrets fail at startup, with no published or default fallback values.
- [MAJOR] Configuration per environment is listed, with safe defaults.

## 2. Authentication, authorisation and tenancy
- [BLOCKER] Every entry point (API, webhook, socket, queue, scheduled job, admin tool) says how callers are authenticated.
- [BLOCKER] The **tenancy model** is explicit: how tenant identity is established, where it's enforced (in code, not in prompts), and how one tenant is prevented from reading or changing another's data.
- [MAJOR] Roles and permissions are listed, with least privilege for service accounts.
- [MAJOR] Sign-in, OTP and other abuse-prone endpoints are rate limited.

## 3. Input handling and injection
- [MAJOR] Untrusted inputs are listed (users, webhooks, files, model output, third-party APIs), with validation at the boundary.
- [MAJOR] For AI features, prompt-injection paths are identified, and tool calls are constrained by code, not instructions.
- [BLOCKER] Any server-side fetch of a URL that callers or models can influence uses an allow-list (no SSRF).

## 4. Transport and browser security
- [MAJOR] TLS everywhere, with certificate verification on. CORS, CSP and cookie settings are stated for browser-facing parts.

## 5. Errors
- [MAJOR] Error contracts are defined: the generic error shape for callers, with detail kept in logs.

## 6. Logging, privacy and data residency
- [BLOCKER] Personal and client data is listed: what's stored, where (region), for how long, who can access it, and the lawful basis or client agreement that covers it.
- [BLOCKER] Logs, traces and analytics exclude personal data at INFO or above, and retention is set.
- [BLOCKER] Card data is never handled by our systems or agents: payments go through the provider's payment link or hosted page.

## 7. Reliability and performance
- [MAJOR] Non-functional requirements have numbers: expected load, latency targets (p95), availability, recovery time and recovery point.
- [MAJOR] **Failure modes** are listed for each dependency: what happens when it is slow, down or returns nonsense. Timeouts, retries with backoff, idempotency and back-pressure are defined.
- [MINOR] Capacity and scaling approach, including what limits growth.
- [MAJOR] State that must survive restarts or span instances (sessions, OTPs, rate-limit counters, locks) lives outside process memory.
- [MAJOR] New services expose health and readiness endpoints.

## 8. AI and agent behaviour
- [BLOCKER] For AI features: the model and provider, what data is sent to them, and whether that's approved (`sandhata-secure-ai-usage`).
- [MAJOR] Guardrails are enforced in code. The eval plan covers behaviour, safety and red-teaming (`sandhata-promptfoo-evals`).
- [MAJOR] Human oversight is defined for consequential actions (money, bookings, messages sent on someone's behalf).

## 9. Dependencies and supply chain
- [MAJOR] New services, libraries and vendors are listed, with licence, maintenance status, cost and an exit plan.

## 10. Data and deploy
- [MAJOR] The data model and migrations are described: forward and back, backfills for large tables, zero-downtime approach.
- [BLOCKER] The previous release's code still runs against the new schema (so rollback works), and shipped migrations are never edited.
- [MAJOR] Every service that reads or writes a shared table is listed, with how each is kept compatible.
- [BLOCKER] **Rollout and rollback** are written: feature flags or staged rollout, how to tell it's working, and how to undo it quickly.
- [MAJOR] Observability: the logs, metrics, dashboards and alerts that prove it works and page someone when it doesn't.

## 11. Testing and evals
- [MAJOR] A test strategy covers unit tests (100% coverage), integration and contract tests, the evals for AI behaviour, and how the rollout is verified.

## 12. Structure, docs and cost
- [MAJOR] The design fits the existing architecture, or says why it doesn't and records an ADR.
- [MINOR] Running cost is estimated (infrastructure, model tokens, vendors), with the main cost drivers named.
- [MINOR] Open questions each have an owner and a date.
