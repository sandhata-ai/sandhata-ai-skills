---
name: sandhata-delivery-planning
description: >-
  Turn a goal, design doc or gaps list into a Sandhata-standard delivery plan:
  a verifiable outcome, vertical-slice tasks with acceptance criteria and a
  definition of done, sequence and dependencies, sizes with assumptions,
  risks, and a test and rollout plan, saved as a living plan file for
  features and epics; and, only
  when asked, GitHub issues. Use when the user asks to plan a feature, epic or
  sprint, break work into tasks or issues, write acceptance criteria,
  estimate work or effort, sequence work, identify dependencies and risks, or
  turn a design
  or gaps list into a backlog. Not for writing the code itself, for code or PR
  review (use sandhata-code-review), or for solution
  design (use sandhata-solution-design).
model: opus
effort: high
metadata:
  owner: ai-practice
  version: 0.1.0
  status: draft
  model-tier: advanced
  adoption: mandatory
---

# Delivery planning

A good plan lets a teammate, or a fresh agent on a standard model, build the work without guessing, and lets a reviewer check it was built. It also plans the work Sandhata keeps finding late: tests to 100% coverage, docs, config, migrations, evals and security checks.

This skill takes the strongest practices from the planning modes of Claude Code, OpenAI Codex (Plan mode and ExecPlans), Cursor and GitHub Copilot, and from widely used planning skills, then adds Sandhata's definition of done and issue format. See `references/sources.md`.

## Model
Planning is advanced-tier work (`docs/model-policy.md`): Opus or Fable, or the most capable model in Cursor, Codex or Copilot. If you aren't on an advanced model and can delegate, hand the work to the `sandhata-planner` agent (it's read-only: see hard rule 1). If you can't, start your output with the model you ran on, and treat the plan as preliminary until an advanced model reviews it.

## Hard rules
1. **No code before approval.** While planning, read, search and run checks that change nothing. Don't edit tracked files, install dependencies, scaffold, create branches or run migrations. "Just do it" mid-plan means: plan how to do it. The one file you may write is the plan itself, and only once the user agrees to save it. If you're running in a read-only agent (for example `sandhata-planner`), don't write files by any other means, such as shell redirection: return the full text to the calling agent or user, who saves it. Don't rely on a tool's plan mode to enforce any of this: in some tools shell commands can still change files while planning.
2. **Never create issues, labels or milestones unless the user asks.** Show them first, then create them on a clear yes.
3. **Explore first, ask second.** Never ask what the repo, the issue or the design already answers.
4. **Decision-complete, self-contained plans.** The implementer has nothing left to decide, and needs only the repo and the plan: real paths, defined terms, linked spec, exact values. No "as discussed", no chat history.
5. **No placeholders.** "TBD", "handle edge cases", "add validation", "write tests" and "update docs" are not tasks. Say which cases, which validation, which tests and which docs.
6. **No secrets or personal data** in plans or issues (`sandhata-secure-ai-usage`).

## Workflow

### 1. Triage
- **Trivial** (one obvious change): say so and skip the plan.
- **Small** (one PR): a short plan in chat, with tasks and acceptance criteria.
- **Feature or epic** (several PRs, several people or agents, or risky areas): the full workflow, saved as a plan file.
- **Unclear what to build** (no design, competing approaches): run `sandhata-solution-design` first, or plan a spike.

### 2. Ground yourself
Read the repo's rules (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, the definition of done, PR template), the design or gaps list, existing issues (`gh issue list`), and the code the work will touch. Note real file paths, existing patterns to follow, and what already exists.

### 3. Make the outcome verifiable
Write the goal so anyone can tell when it's met:
- **Outcome:** what is true for users or the business afterwards.
- **Evidence:** how we'll know (a test, a metric, a demo, an eval result), with a threshold.
- **Scope and non-goals:** what's in, and what's explicitly out.
- **Constraints:** deadlines, budgets, compliance, tech that must or mustn't be used.
- **Stop-and-ask condition:** what would make you stop and come back (an assumption breaking, a risk materialising).

### 4. Resolve unknowns
Sort every unknown:
- **Discoverable facts:** look them up in the repo, docs or issues. Don't ask.
- **Preferences and trade-offs:** ask early, in **one** organised message, only questions whose answers change what gets built. Give 2 to 4 options with your recommended default for each.
- If the user doesn't answer, go with your defaults and list them under **Assumptions**, visibly. A default the user never saw is one they couldn't reject.
- Where the approach itself is open, show 2 or 3 options with trade-offs and a recommendation, and record the choice in the Decision log. For a significant architectural choice, hand over to `sandhata-solution-design` for an ADR.

### 5. Decompose into vertical slices
- Each task is a **vertical slice**: it delivers a thin piece of working behaviour end to end, is testable on its own, and leaves main releasable. Don't plan horizontal layers ("all the DB work, then all the API").
- **Right size:** the smallest unit with its own test cycle that a reviewer could approve or reject on its own. Typically one PR of about 400 changed lines or fewer, and one to three days. Fold setup, config, docs and migrations into the task that needs them.
- Each task states its **interfaces**: what it consumes from earlier tasks and what it produces for later ones (endpoints, functions, tables, events, with names and shapes), so tasks can go to different people or agents and still fit.
- Each task has **acceptance criteria** you can observe: given, when, then, with the command or test that shows it, including unhappy paths (invalid input, no permission, another tenant, a dependency timing out). Prefer a test that fails before the change and passes after.
- Each task carries the **definition of done** (`references/definition-of-done.md`) for the areas it touches.
- Use a **spike** (time-boxed, throwaway, ends in a decision) when you can't size or design a task yet. Mark prototypes as such, with promote-or-discard criteria.

### 6. Sequence
- Order by dependency, then by risk: **risky and unknown first**, so surprises arrive early.
- Prefer additive changes before removals, and migrations before the code that needs them (expand, migrate, contract).
- Mark which tasks can run **in parallel** without touching the same files.
- Group tasks into **milestones**, each independently verifiable, with a one-line "how we'll know it works".

### 7. Size
Use the team's scale, or T-shirt sizes, with assumptions and confidence (`references/estimation.md`). Sizes include tests, docs, config, migrations, evals and review. Give totals as a range.

### 8. Risks, tests and rollout
- **Risks:** auth, tenancy, secrets, money, migrations, concurrency, third parties, prompts and models, personal data. For each: likelihood, impact, mitigation, owner.
- **Review focus:** the 3 to 5 failure modes most likely to slip past the planned tests. Give each one a test in the task that owns it.
- **Test plan:** unit (100% coverage), integration and contract tests, evals for AI behaviour (`sandhata-promptfoo-evals` if installed, otherwise the repo's eval suite), and how the release is verified.
- **Rollout and rollback:** feature flags or staged rollout, monitoring, and how to undo each step. Steps should be safe to repeat.
- **Model tier per task:** `standard` for routine work, `advanced` for the risky areas above.

### 9. Self-review, then hand over
Before presenting, check:
- Every requirement in the goal or design maps to at least one task.
- No placeholders, and every term and interface is defined once and used consistently.
- Every task has observable acceptance criteria and its definition-of-done items.
- Review focus items each have an owning test.
- The plan is proportionate: not longer than the code it describes, and not so vague it could mean anything.

For a feature or epic, have a fresh reviewer (a subagent on an advanced model, or a teammate) read the plan as the builder would and list what they'd still have to ask. Answer what the plan already covers by improving the plan, decide minor points yourself and mark them as your call, and bring the rest to the user in one message.

Present the plan and ask for approval. **Don't end with "shall I proceed?" filler**, and don't take a vague "sounds good" as approval of a plan the user hasn't seen. Recommend how to execute it: inline in one session, or one task per implementer (subagent or person) with a review after each task (`sandhata-review-before-push`) and a final whole-branch review.

### 10. Save and keep it alive
- Save the plan, once agreed (or return it for saving if you're read-only, per hard rule 1), to the repo's plans folder, or `docs/plans/YYYY-MM-DD-<topic>.md`, using `assets/plan-template.md`. Link it from the design doc and the issues, and link them back. (Tool plan files such as `.cursor/plans/` or `~/.claude/plans/` are fine while drafting, but the agreed plan lives in the repo.)
- While the work runs, the plan is a **living document**: tick **Progress** with dates, record **Decisions** (what, why, who, date, cost if wrong), note **Surprises** with evidence, and update every affected section when the plan changes, with a change note at the end. Progress lives in the file, not only in chat, so it survives a new session. When tasks run in parallel on separate branches, track progress in the issues or PRs instead, and have the plan owner update Progress between merges, so PRs don't conflict on the plan file.
- If a build goes wrong because the plan was wrong, fix the plan and re-run the task, rather than patching with follow-up prompts.

### 11. Create issues (only when asked)
Use `references/issue-template.md` for every issue and `references/branches-and-prs.md` for branch and PR names.
1. Show the issues (title, labels, body) and the labels you'll use, and get a yes.
2. `gh label list --limit 200` first. Reuse existing labels. Only create new ones if the user agrees.
3. Create in dependency order, so "Depends on #N" links point at real issues: `gh issue create --title ... --body-file - --label ...`.
4. Add `AB#<id>` when the repo uses Azure Boards, only with an ID the user or the source design gives you. Never invent one: if it's missing, ask, or leave it out and list it under Open questions.
5. Report the created issue numbers and update the plan file with them.

## Output contract
A plan in chat or in the plan file, with these sections (see `assets/plan-template.md`): Goal and evidence, Scope and non-goals, Context, Assumptions, Approach and decision, Milestones, Tasks (each with files, interfaces, steps, acceptance criteria, definition of done, size, dependencies, risk and model tier), Risks, Review focus, Test plan, Rollout and rollback, Open questions, and the living sections (Progress, Decision log, Surprises, Change notes).

## References
- `references/issue-template.md`: the issue format, labels, acceptance criteria and spikes
- `references/definition-of-done.md`: what "done" includes, by area
- `references/estimation.md`: sizes, assumptions, confidence and ranges
- `references/branches-and-prs.md`: branch names, Conventional Commit PR titles, PR size and order
- `references/sources.md`: where each practice comes from
- `assets/plan-template.md`: the plan file skeleton
