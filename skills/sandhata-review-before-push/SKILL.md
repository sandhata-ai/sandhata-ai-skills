---
name: sandhata-review-before-push
description: >-
  Mandatory loop for AI agents that write code: before any commit is pushed,
  hand the change to an independent reviewer subagent (a different, preferably
  advanced, model), address every finding, and repeat until the reviewer finds
  no blockers. Use whenever you, the AI agent, have generated or changed code
  and are about to commit, push, open a PR or say the work is done, in any
  language. Not for reviewing someone else's PR (use sandhata-code-review).
metadata:
  owner: ai-practice
  version: 0.1.0
  status: draft
  model-tier: adaptive
  adoption: mandatory
---

# Review before push

**The rule:** code an agent writes is never pushed on its author's word alone. A second agent, the **reviewer**, runs on a **different model, preferably an advanced one**, and reviews the change. The author addresses every finding **before** the push.

Why: an author model tends to approve its own blind spots. A separate reviewer, with fresh context and ideally a stronger model, catches what self-checks miss (`docs/model-policy.md` in the skills repo).

## The loop

```
author writes code
   └─▶ self-checks pass (format, lint, tests, 100% coverage, secret scan)
         └─▶ reviewer subagent reviews the diff (different / advanced model)
               ├─ BLOCKER or MAJOR findings ─▶ author fixes each one ─▶ back to self-checks
               └─ no BLOCKER or MAJOR ─▶ commit, push, PR with the review record
```

### 1. Self-checks first (author)
Run the repo's own format, lint and test commands, then the review skill's mechanical gates:
- the secrets and forbidden-file scan (`check_pr_hygiene.py --staged`, or `--base <base>` on a branch)
- coverage at 100% (`coverage_gate.py`)

Fix everything they report. Don't spend reviewer time on what a tool can find.

### 2. Hand the change to an independent reviewer
Start a **subagent** whose job is only to review. It must not be the agent that wrote the code.

| Tool | How |
|---|---|
| Claude Code | Use the `sandhata-reviewer` agent (Opus, high effort). If you're already on Opus, it still runs in its own fresh context. Fable is an acceptable alternative where available. |
| GitHub Copilot (VS Code, CLI) | Hand off to the `sandhata-reviewer` custom agent (`.github/agents/`), which pins an advanced model. |
| OpenAI Codex | Start a separate run with `codex --profile sandhata-advanced` and ask it to review the diff with `sandhata-code-review`. |
| Cursor, or no subagent support | Open a **new chat** on the most capable model, run `sandhata-code-review` on the diff, and paste the findings back. Say in the PR that the review was a separate session, not a subagent. |

**Brief the reviewer.** It knows only what you give it:
- what changed and why (the issue or plan), and the base branch or commit range
- the commands it can run (tests, coverage, the hygiene scan)
- **"Review this diff with the `sandhata-code-review` skill, adversarially. Report findings back to me as `path:line [SEVERITY] title / scenario / fix`. Don't post to GitHub and don't edit files."**

Give it the code and the goal, **not your own opinion that the code is correct**. A reviewer told "this is fine, just confirm" tends to confirm.

### 3. Address every finding (author)
- **BLOCKER and MAJOR:** fix them all. If you believe a finding is wrong, don't skip it silently. Answer it with evidence (the guard elsewhere, the test that covers it), and let the reviewer confirm on the next round.
- **MINOR and NIT:** fix them if cheap. Otherwise list them in the PR description as known follow-ups.
- Re-run the self-checks after the fixes.

### 4. Re-review until clean
Send the updated diff back to the **same reviewer** (so it can check its earlier findings) or a fresh one. Repeat until there are no BLOCKER or MAJOR findings.
- Stop after **3 rounds**. If findings keep coming back, the plan is wrong. Escalate to the `sandhata-planner` agent or to a human, and **don't push**.

### 5. Commit, push and record it
Only now commit and push. Add this to the PR description:

```
Pre-push review: sandhata-reviewer (Claude Opus, high effort), 2 rounds.
Round 1: 2 blockers, 1 major, all fixed. Round 2: clean. Open minors: 1 (listed below).
```

The PR still gets its normal review (`sandhata-code-review` and a human code owner). This loop happens *before* that, so human reviewers see cleaner changes.

## Rules
- **No push without a clean independent review.** That covers "small" changes, test-only changes and fixes made in response to PR comments. The only exceptions are docs-only or comment-only changes with no code, config or dependency lines.
- **The reviewer never edits the code.** The author owns every change.
- **Use a different model where possible.** Prefer advanced (Opus or Fable). If only one model is available, still use a separate subagent or session with fresh context, and say so in the PR record.
- **Never pass secrets to the reviewer.** Give it the diff and commands, not `.env` contents or tokens.
- **Don't game the loop.** No splitting a change to dodge review, no disabling checks, and no marking findings resolved without changing the code or giving evidence.
- If the user explicitly tells you to push without review, say clearly that this breaks the Sandhata standard, and record "pre-push review skipped at user request" in the PR.
