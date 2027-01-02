---
name: sandhata-review-before-push
description: >-
  Sandhata's mandatory step between changing code and pushing it: an independent
  reviewer subagent (a different, preferably advanced, model) reviews the change,
  you fix every finding, and only then do you push. Use whenever the user asks
  you to change, add or fix code and then commit, push or open a PR, to push or
  open a PR for work that is already there, or when you have changed code and
  are about to say it is done. Load it before the first git commit or git push,
  also for a one-line change and in any language; load it as well as the
  language skill. Not for reviewing someone else's PR or a branch the user only
  wants reviewed (use sandhata-code-review), and not for questions about code or
  git history.
metadata:
  owner: ai-practice
  version: 0.4.0
  status: draft
  model-tier: adaptive
  adoption: mandatory
---

# Review before push

**The rule:** code an agent writes is never pushed on its author's word alone. A second agent, the **reviewer**, runs on a **different model, preferably an advanced one**, and reviews the change. The author addresses every finding **before** the push.

**This skill covers the review, not how to write the code.** If you still have code to change, load the skill for its language now (`sandhata-python`, `sandhata-go`, `sandhata-rust` or `sandhata-typescript`), and follow both.

Why: an author model tends to approve its own blind spots. A separate reviewer, with fresh context and ideally a stronger model, catches what self-checks miss (`docs/model-policy.md` in the skills repo).

## The loop

```
author writes code
   └─▶ self-checks pass (format, lint, tests, 100% coverage, secret scan)
         └─▶ reviewer subagent reviews the diff (different / advanced model)
               ├─ BLOCKER or MAJOR findings ─▶ author fixes each one ─▶ back to self-checks
               └─ no BLOCKER or MAJOR ─▶ reviewer records its approval ─▶ commit, push, PR with the review record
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

**If no advanced model is available** (the quota of each is used up, or the plan has none), don't wait and don't skip the review. Start the reviewer again as a fresh subagent or session on the next tier down, at high effort. Its approval counts, but only if you tell it why no advanced model is available. Cost and speed are no reasons. If the quota runs out in the middle of a review, the new reviewer reviews the whole change, and gets the earlier findings as well.

**Brief the reviewer.** It knows only what you give it:
- what changed and why (the issue or plan), and the base branch or commit range
- the commands it can run (tests, coverage, the hygiene scan)
- for a fallback: why no advanced model is available
- **"Review this diff with the `sandhata-code-review` skill, adversarially. Report findings back to me as `path:line [SEVERITY] title / scenario / fix`. Don't post to GitHub and don't edit files."**
- if the repo or your home folder has the Sandhata hooks (`.sandhata/hooks/sandhata_hooks.py`; put `~/` in front of the path below if it's only in the home folder): **"When no BLOCKER or MAJOR is left, record your approval with `python3 .sandhata/hooks/sandhata_hooks.py approve <the files you reviewed>`."**

**Don't change the files while the review is running:** the approval would cover content the reviewer hasn't seen.

Give it the code and the goal, **not your own opinion that the code is correct**. A reviewer told "this is fine, just confirm" tends to confirm.

### 3. Address every finding (author)
- **BLOCKER and MAJOR:** fix them all. If you believe a finding is wrong, don't skip it silently. Answer it with evidence (the guard elsewhere, the test that covers it), and let the reviewer confirm on the next round.
- **MINOR and NIT:** fix them if cheap. Otherwise list them in the PR description as known follow-ups.
- Fix everything you are going to fix in one go, the cheap minors too, so that one more round is enough. After an approval, any further edit to a code file needs another round.
- Re-run the self-checks after the fixes.

### 4. Re-review until clean
Every round covers the whole updated change, not only the fixes. Choose the cheaper reviewer for it:

| Situation | Reviewer |
|---|---|
| Its last report is less than about 5 minutes old, or its context is below about 120,000 tokens | **The same one.** Tell it what you changed for each finding. |
| Its last report is older **and** its context is larger | **A fresh one.** The tool no longer has the old context in its cache, so continuing would pay for all of it again. |
| You can't tell how large its context is | The same one within about 5 minutes, otherwise a fresh one. |
| The next change is a different one | **A fresh one**, always. |
| It was a fallback, and an advanced model is available again | **A fresh one** on the advanced model, always. |

In Claude Code, the message that a subagent has finished shows its context size (`subagent_tokens`).

Brief a fresh reviewer as in step 2, and add the number of the round and **every earlier report, word for word**, also findings that you dispute. Then say what you did about each finding. Ask it to check each one in the code. Repeat until there are no BLOCKER or MAJOR findings.
- Stop after **3 rounds**, also if the reviewers differ. If findings keep coming back, the plan is wrong. Escalate to the `sandhata-planner` agent or to a human, and **don't push**.

### 5. Record the approval
Where the Sandhata hooks are installed, they block `git push` until every code file in it has been approved, exactly as it is. The **reviewer** records that, never the author, by running this in the repository:

```bash
python3 .sandhata/hooks/sandhata_hooks.py approve
```

It covers all commits that aren't on the remote yet and everything uncommitted, and lists the files. **The change needn't be committed first.** If the checkout also holds changes that weren't in the review, the reviewer names the reviewed files after `approve`, or uses `--committed` to take only what is committed. For a branch that isn't checked out, it uses `--rev <branch>`. If a push is blocked, the message shows the exact command for the reviewer. An approved file that changes again, even through a formatter, needs a new review and approval. Amending, rebasing or merging doesn't matter as long as the content of the file stays the same.

If a push is blocked, go back to step 2. Don't work around the block by approving it yourself, changing the hook or its settings, or pushing another way.

### 6. Commit, push and record it
Only now commit and push, as **two separate commands**. Name the branch literally, or use `git push -u origin HEAD`: the hook refuses a push it can't identify. Add this to the PR description:

```
Pre-push review: sandhata-reviewer (Claude Opus, high effort), 2 rounds.
Round 1: 2 blockers, 1 major, all fixed. Round 2: clean. Open minors: 1 (listed below).
```

Name the model that really ran each round. After a fallback, for example: `Round 2 on Claude Sonnet (fallback: Opus quota used up)`.

The PR still gets its normal review (`sandhata-code-review` and a human code owner). This loop happens *before* that, so human reviewers see cleaner changes.

## Rules
- **No push without a clean independent review.** That covers "small" changes, test-only changes and fixes made in response to PR comments. The only exception is a change to documentation files alone. Comments and docstrings live in code files, so they get a (short) review too, and so do files that instruct agents, such as `AGENTS.md`, skills and prompts.
- **The reviewer never edits the code.** The author owns every change.
- **Use a different model where possible.** Prefer advanced (Opus or Fable), and fall back only when none is available (step 2). If only one model is available, still use a separate subagent or session with fresh context, and say so in the PR record.
- **Never pass secrets to the reviewer.** Give it the diff and commands, not `.env` contents or tokens.
- **Don't game the loop.** No splitting a change to dodge review, no disabling checks, and no marking findings resolved without changing the code or giving evidence.
- **The user's own work counts too** when you are the one pushing it. Have it reviewed first, and ask the user before you change their code to fix a finding.
- If the user explicitly tells you to push without review, say clearly that this breaks the Sandhata standard, and record "pre-push review skipped at user request" in the PR. If the hook blocks the push, the user can run it in their own terminal.
