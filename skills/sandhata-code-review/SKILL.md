---
name: sandhata-code-review
description: >-
  Reviews code changes (a diff, staged changes, a branch or a pull request)
  against Sandhata's code review standards and reports findings ranked by
  severity. Use when the user asks to review code, review a PR or diff, check
  changes before committing or merging, or asks "is this ready to merge?".
  Do not use for writing new features or for general code explanations.
metadata:
  owner: ai-practice
  version: 0.1.0
  status: draft
---

# Sandhata code review

<!-- DRAFT: the AI Practice and Engineering must review this content before it is marked approved. -->

## When to use

- The user asks for a review of a diff, staged changes, a branch or a pull request.
- The user asks whether a change is ready to merge.

## Steps

1. **Establish scope.** Work out exactly what changed: the staged diff, the branch compared with its base, or the PR. Review only the changed lines and the code they directly affect.
2. **Understand intent.** Read the PR description, commit messages or linked ticket. A change can be correct code and still the wrong change.
3. **Review in this order.** Stop and report early if you find a blocker.
   1. **Correctness**: logic errors, unhandled edge cases, broken error handling, race conditions.
   2. **Security and data**: secrets in code, injection, missing authorisation checks, personal or client data in logs. Apply the `sandhata-secure-ai-usage` rules.
   3. **Tests**: do new or changed behaviours have tests, and do they test the behaviour rather than the implementation?
   4. **Maintainability**: naming, duplication, dead code, unclear abstractions.
   5. **Docs**: README or ARCHITECTURE updated where the behaviour or setup changed.
4. **Verify before you report.** For each finding, re-read the code and confirm it's real. Drop anything you can't back up with a concrete failure scenario.

## Output format

Start with a one-line verdict, then the findings, most severe first:

```
Verdict: Changes requested — 1 blocker, 2 majors.

[BLOCKER] src/payments/refund.py:42 — Refund amount isn't validated against the original charge.
  Scenario: a refund request of 500 on a 50 charge succeeds.
  Fix: reject when amount > charge.remaining_refundable.

[MAJOR] ...
[MINOR] ...
[NIT] ...
```

Severity levels:
- **BLOCKER**: wrong behaviour, security issue or data loss. Must be fixed before merge.
- **MAJOR**: likely bug, missing tests for new behaviour, or missing docs.
- **MINOR**: maintainability issue worth fixing now.
- **NIT**: style or preference. Optional.

## Rules

- Every finding names a file and line and gives a concrete scenario. *Why:* findings without evidence waste reviewers' time and erode trust in AI reviews.
- Don't restate what the code does. Report only problems and risks.
- If there are no findings, say so plainly. Don't invent issues to look thorough.
- Respect the repo's own conventions (linters, `AGENTS.md`, `CLAUDE.md`, contributing guide) over general preferences.
