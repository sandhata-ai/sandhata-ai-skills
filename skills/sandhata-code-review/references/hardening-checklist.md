# Hardening checklist

Each item is a class of gap Sandhata has seen in real codebases. Check every changed file against every area it could touch. Each line shows the default severity.

## 1. Secrets and configuration
- [BLOCKER] Secrets in any added line: provider keys (Stripe `sk_live_`/`sk_test_`, Cal.com `cal_live_`, OpenAI, Anthropic, Google, AWS, GitHub, Slack, Twilio, SendGrid), private keys, service-account JSON, passwords in URLs, high-entropy values assigned to `*SECRET*`, `*PASSWORD*`, `*API_KEY*` or `*TOKEN*`. This includes **deploy scripts, prompt templates, test files, eval configs and docs**.
- [BLOCKER] Committed `.env`, `.env.*`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `id_rsa*`, `credentials*.json`, `*.tfstate`, kubeconfig. Only `.env.example`, `.env.sample` and `.env.template` with placeholder values are allowed, and env files without secrets that the repository lists in `.sandhata/allowed-env-files`.
- [BLOCKER] Secrets placed in **LLM prompt text**. The model can be talked into repeating them, and prompts get logged. Secrets go in server-side tool calls.
- [BLOCKER] A secret read from a variable exposed to the browser (`NEXT_PUBLIC_*`, `VITE_*`, `REACT_APP_*`).
- [BLOCKER] A **fallback default for a required secret** (for example a JWT key defaulting to a published string). A missing required secret must stop startup.
- [MAJOR] A new environment variable that isn't in `.env.example` and each environment's deploy config, or a new secret that isn't in the secret manager.
- [MAJOR] A secret passed on the command line, or printed in logs or errors.

## 2. Authentication, authorisation and tenancy
The full rules, fixes and templates are in `sandhata-access-control`.

- [BLOCKER] A new route, webhook or WebSocket **without authentication**. Webhooks verify an HMAC or the provider signature, and sockets verify a short-lived signed token, on every request, in every environment.
- [BLOCKER] **Cross-tenant access**: an organisation or tenant ID taken from the request body, path or query instead of the verified identity, or an object loaded by ID without an org-scope check. Use the shared org-scope dependency, not a local helper.
- [BLOCKER] Signature or permission checks that can be switched off per environment, or that are "warn only".
- [MAJOR] Every route has a **wrong-tenant test** that proves one org's token can't read or change another's data.
- [MAJOR] Sign-in, OTP and password routes are **rate-limited** per IP and per account, with lockout and one generic error message. No "user not found" enumeration.
- [MAJOR] API keys that never expire, or that are compared with `==` instead of a constant-time compare.

## 3. Input handling and injection
- [BLOCKER] **Raw SQL** built with string formatting. Use parameters or the ORM, and keep SQL in a data or repository layer rather than in routers.
- [BLOCKER] **SSRF**: an outbound URL that comes from the request instead of config or an allow-list.
- [MAJOR] `float()` or `int()` on request input without validation (NaN or infinity injection). Validate at the boundary with schemas.
- [MAJOR] An ID or file name from outside used in a path without validation.
- [BLOCKER] `eval`, `exec`, `pickle` or `yaml.load` on untrusted data, or `subprocess` with `shell=True` and interpolated input.

## 4. Transport and browser security
- [BLOCKER] TLS verification disabled (`verify=False`, `rejectUnauthorized: false`, `InsecureSkipVerify`).
- [MAJOR] `ws://` or `http://` outside localhost fallbacks.
- [MAJOR] CORS allowing any origin on credentialed APIs. It must be limited to known origins.
- [MAJOR] Missing security headers on web front-ends (Content-Security-Policy, HSTS, frame protection), or divergent public-route lists.

## 5. Errors
- [MAJOR] Broad `except Exception` (or `catch (e) {}`) that swallows silently. Catch specific exceptions, and log with the stack trace.
- [BLOCKER] **Raw exception text returned to callers** or to the model. Return the standard error shape with a generic message and a request ID.
- [MAJOR] Inconsistent error response shapes across endpoints.

## 6. Logging and personal data
- [MAJOR] `print()` or `console.log` in service code instead of the structured logger.
- [BLOCKER] Caller speech, transcripts, chat text, phone numbers, names, emails, policy numbers or other personal identifiers (such as a passport or national insurance number) logged at INFO or above, unmasked. Use the shared redaction helper. An internal record ID, such as an order, tenant, user or request ID, isn't meant here, unless its value is itself personal, such as an email address used as the ID.
- [MAJOR] Log lines on a request or call path without the request or call ID.
- [BLOCKER] Card data spoken, typed, stored or logged. Payments go by link only.

## 7. Reliability and performance
(For an endpoint, a webhook or a call to another company's API, use `sandhata-api-design` as well.)
- [BLOCKER] A payment, order or message to a customer that **happens twice when the request or event is repeated**: no idempotency key, unique constraint or stored event ID, or one that's checked in a separate transaction.
- [BLOCKER] A change that breaks clients of a released API (a field removed, renamed or retyped, a new required input) without the PR saying who uses it and why it's safe.
- [MAJOR] What clients see has changed, and the service's **OpenAPI file isn't updated**, or a new API service comes without one. It's generated from the code, committed, and compared in CI. Not for a web app's own pages, or a change that leaves the generated file as it was.
- [MINOR] Such a change in a service that was there before and has **no OpenAPI file**. Suggest a follow-up task, once (`sandhata-api-design` has the setup). It doesn't hold up this PR.
- [MAJOR] A list endpoint without a maximum page size.
- [MAJOR] An outbound HTTP or provider call **without a timeout**, or without retry and backoff on 429 or 5xx, where appropriate.
- [BLOCKER] **Blocking calls on the async event loop** in latency-critical paths (live calls): token refreshes, DB queries, sync HTTP. Use async clients or `asyncio.to_thread`, and cache credentials.
- [MAJOR] Per-request or per-call state added to module-level dicts that is **never freed** on every path (for example only cleaned up in one provider's callback). Use a per-call object cleared on close, with a size or TTL limit.
- [MAJOR] State that must survive restarts or span instances (OTP codes, sessions) kept **in process memory**. Use the DB or Redis with an expiry.
- [MAJOR] No health or readiness endpoint for a new service.

## 8. AI and agent behaviour
- [BLOCKER] A guardrail implemented **only as prompt text**. Checks on output, tool-call arguments and blocked topics must run in code, outside the model.
- [MAJOR] A prompt, tool definition, model or guardrail change without **eval results** in the PR.
- [MAJOR] Tool calls whose arguments aren't validated server-side against the tenant's data and permissions.
- [MAJOR] Large prompts kept as Python functions instead of versioned template files.

## 9. Containers, dependencies and supply chain
- [MAJOR] Unpinned dependencies, or a lockfile not updated with the manifest. Treat lockfile changes as code.
- [MAJOR] Changes in a generated or vendored file that were neither compared with the source nor all read (step 1 of the skill).
- [BLOCKER] `curl … | sh` or similar in a Dockerfile.
- [MAJOR] A container running as root (no `USER`), a base image not pinned by digest, or a runtime version past end of life (for example Python older than 3.10).
- [MAJOR] Dev and test dependencies installed in the production image.
- [MAJOR] A new Semgrep, pip-audit, npm audit or Trivy finding introduced by the change. A suppression (`nosemgrep`, ignored advisory) without a reason on the same line.

## 10. Data and deploy
(For a migration, use `sandhata-db-migrations` as well. For Terraform or a deployment, use `sandhata-cloud-deploy`.)
- [BLOCKER] A migration edited after it shipped, or a schema change the previous release's code can't run against (it breaks rollback).
- [MAJOR] A statement that blocks a large or busy table: one that rewrites or scans it under a strong lock, an index not built `concurrently`, or no `lock_timeout`.
- [MAJOR] A shared table changed without checking every service that reads it.
- [BLOCKER] A Terraform plan that deletes or replaces something with data, or opens it to the internet, without the PR saying so and why.
- [MAJOR] Infrastructure changed outside IaC, or without the `terraform plan` output in the PR.

## 11. Tests and coverage
- [BLOCKER] **Unit test coverage below 100%**, on changed lines or for the package total. List the uncovered changed lines inline.
- [BLOCKER] Failing tests or red CI.
- [MAJOR] A bug fix without a test that fails without it.
- [MAJOR] Tests that only exercise mocks of the integrated system, assert nothing meaningful, or skip silently.
- [MAJOR] Unit tests that touch the network or a real database.

## 12. Structure and docs
- [MINOR] Files growing past roughly 800 lines, or routers that do data access directly. Suggest a split by feature or a repository module.
- [MAJOR] README or ARCHITECTURE not updated when behaviour, endpoints, configuration or structure change.
- [MINOR] Comments that restate the code, or carry issue numbers that belong in the commit message.
