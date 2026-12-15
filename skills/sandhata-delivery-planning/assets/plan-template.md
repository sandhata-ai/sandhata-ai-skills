# Plan: <feature or epic>

- **Status:** draft | approved | in progress | done
- **Owner:** <name or role> · **Date:** YYYY-MM-DD
- **Design / spec:** <link> · **Issues:** <links, once created>

## Goal and evidence
- **Outcome:** what is true afterwards, for users or the business.
- **Evidence:** the test, metric, demo or eval that proves it, with a threshold.
- **Stop and ask if:** the condition that sends this back to the owner.

## Scope
- **In:** ...
- **Out (non-goals):** ...
- **Constraints:** deadlines, budget, compliance, required or forbidden tech.

## Context
What exists today, with real paths (`apps/api/app/routes/bookings.py`), patterns to follow, and any terms a newcomer needs defined.

## Assumptions
- A1: ... (what changes if this is false)

## Approach and decision
Options considered (2 or 3, one line each), the one chosen and why. Link an ADR for significant decisions.

## Milestones
1. **M1: <name>.** What works at the end, and how we'll know (the command, test or demo).
2. **M2: ...**

## Tasks

### T1: <imperative title> (M1)
- **Why:** one line.
- **Files:** create `...`, modify `...`, test `...`
- **Consumes:** nothing | T0's `GET /bookings/{id}`
- **Produces:** `POST /bookings/{id}/reschedule` returning `{id, start, end}`
- **Steps:**
  - [ ] Write the failing test for <case>; run `<command>` and see it fail
  - [ ] Implement <thing>
  - [ ] Run `<command>`; expect <output>
  - [ ] Docs, config and changelog as listed in the definition of done
- **Acceptance criteria:**
  - [ ] Given <context>, when <action>, then <result> (`<test or command>`)
  - [ ] Unhappy path: <invalid input / no permission / other tenant / timeout> gives <result>
- **Definition of done:** the items from `definition-of-done.md` that apply.
- **Size:** S (assumes ...; confidence high) · **Depends on:** — · **Can run in parallel with:** T2
- **Risk:** tenancy · **Model tier:** advanced
- **Branch / PR:** `feat/reschedule-endpoint` / `feat(bookings): reschedule an appointment`

## Risks
| Risk | Likelihood | Impact | Mitigation | Owner |
|---|---|---|---|---|

## Review focus
The 3 to 5 failure modes most likely to slip past the tests above, each with the task whose test covers it.

## Test plan
Unit (100% coverage), integration and contract, evals for AI behaviour, release verification.

## Rollout and rollback
Flags or stages, what to monitor, and how to undo each step.

## Open questions
- Q1: ... (owner, needed by date)

---

## Progress
- [ ] YYYY-MM-DD T1 started
- [x] YYYY-MM-DD T0 done (PR #...)

## Decision log
- YYYY-MM-DD, <who>: <decision>. Why: ... Cost if wrong: ...

## Surprises
- YYYY-MM-DD: <what we found>, evidence: <link or output>. Effect on the plan: ...

## Change notes
- YYYY-MM-DD: <what changed in this plan and why>
