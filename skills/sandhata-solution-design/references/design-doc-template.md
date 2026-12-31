# Design doc template

Size the document to the decision. A small change needs a few paragraphs. A new service or a cross-team change needs the full template. Delete sections that don't apply, but write "not applicable, because ..." for the security, privacy, tenancy and rollback sections rather than deleting them.

Versions, support end dates, quotas and prices go stale: look them up and record the source and the date checked, or mark them `unverified`.

Save it in the repo: `docs/design/YYYY-MM-DD-<topic>.md` (or the repo's own design folder), next to the ADRs it produces.

```markdown
# Design: <title>

- **Status:** draft | in review | approved | superseded by <link>
- **Author(s):** · **Reviewers:** · **Date:**
- **Issue / epic:** <link> · **ADRs:** <links>

## 1. Context
The problem in two to five sentences, who has it, and why now. Link the evidence
(incidents, requests, metrics). Describe the current system, with paths and diagrams.

## 2. Goals and non-goals
- **Goals:** measurable where possible ("p95 under 300 ms", "onboard a tenant in a day").
- **Non-goals:** what this design deliberately doesn't do, so reviewers don't ask.
- **Anti-goals:** outcomes that would make this a failure even if it technically works
  ("callers wait longer than today", "support needs database access to fix bookings").

## 3. Requirements
- **Functional:** the behaviours, as user-visible outcomes.
- **Non-functional:** load, latency, availability, recovery time and point, data volumes,
  cost ceiling, compliance. Numbers, not adjectives.

## 4. Constraints and assumptions
What we can't change (tech, vendors, deadlines, client rules) and what we're assuming,
with what changes if each assumption is wrong.

## 5. Options considered
For each of 2 or 3 real options (include "do nothing" or "buy, not build" where they apply):
a short description, how it meets the goals, its costs and risks.

| Driver | Option A | Option B | Option C |
|---|---|---|---|

## 6. Decision
The option chosen and why, tied to the drivers. One ADR per significant decision.

## 7. Architecture
Diagrams (see `diagrams.md`): context, containers with trust boundaries, and a sequence
diagram for the main flow and the main failure path. Describe each component's
responsibility and what it owns.

## 8. Data model
Entities, ownership, retention, and the migration path from today's schema (expand,
migrate, contract). Volumes and growth.

## 9. Interfaces and contracts
- **APIs:** an OpenAPI or AsyncAPI fragment for each new or changed endpoint or event:
  request, response, the error model, auth, idempotency keys, pagination, rate limits,
  and versioning and deprecation for changes to existing contracts. The rules are in
  `sandhata-api-design`.
- **Integrations:** for each external system, the direction, payload, frequency and SLA,
  sync or async, retries and ordering, dead-letter handling, and who owns the contract.

## 10. Tenancy and isolation
How tenant identity is established and enforced at each layer, in code, and how
cross-tenant access is prevented and tested.

## 11. Security and threat model
Trust boundaries, entry points, assets, and threats per boundary (STRIDE is a useful
prompt: spoofing, tampering, repudiation, information disclosure, denial of service,
elevation of privilege), with mitigations. Say what an attacker **can't** do too, so
severity isn't inflated. A small threat table helps: ID, threat, existing control, gap,
mitigation, residual risk. Secrets: what, where, rotation.

## 12. Privacy and data residency
Personal and client data handled, region, retention, access, lawful basis or client
agreement. What goes to AI providers, and whether that's approved.

## 13. AI behaviour (when the design uses models or agents)
Models and providers, prompts and tools, guardrails enforced in code, human oversight,
eval and red-team plan, cost per request.

## 14. Failure modes and resilience
Per dependency: slow, down, wrong. Timeouts, retries, idempotency, back-pressure,
degraded modes.

## 15. Observability
Logs (no personal data at INFO or above), metrics, traces, dashboards, alerts and who is paged.

## 16. Rollout and rollback
Feature flags or stages, migration order, how we know it works, and how to undo it.

## 17. Testing and evals
Unit (100% coverage), integration and contract, load, evals for AI behaviour, and
release verification.

## 18. Cost
Infrastructure, licences and model tokens, at expected and peak load.

## 19. Open questions
Each with an owner and a date.

## 20. Handoff
- Milestones and vertical slices the design implies.
- Global constraints the plan must copy exactly (limits, versions, regions, names).
- Risky areas that need advanced-tier implementation.
- Each ADR's confirmation, as a test or check to plan.
- Open questions, with owners.
```
