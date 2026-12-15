# Issue template

Every issue a plan produces uses this shape, so a standard-tier agent or a new joiner can pick it up without asking. Keep each section short. Write facts, not intentions.

```markdown
## Why
One or two sentences: the user or business problem, and what happens if we don't do it.

## What to build
The behaviour to add or change, from the outside in (API, UI, job, prompt). Name the
interfaces and data involved. Link the design doc or ADR if there is one.

## Current state
What exists today, with file paths (`apps/api/app/routes/bookings.py:42`). Say what is
missing or wrong. Write "none" for greenfield work.

## To do
- [ ] Ordered, concrete steps. Each one is checkable.
- [ ] Tests: the cases to add (happy path, edge cases, the regression for a bug).
- [ ] Docs, config (`.env.example`, deploy config) and migrations, if touched.
- [ ] Evals, if prompts, tool definitions, models or guardrails change.

## Acceptance criteria (Done when)
- [ ] Given <context>, when <action>, then <observable result>.
- [ ] Each criterion can be shown by a test, a command or a screenshot.
- [ ] The definition of done is met (see below).

## Definition of done
- [ ] 100% unit test coverage, on changed lines and for the package total; the suite passes
- [ ] No secrets, keys or `.env` files committed; secret scan clean
- [ ] Docs, `.env.example` and CHANGELOG updated where affected
- [ ] Evals updated and green for prompt, tool, model or guardrail changes
- [ ] Independent pre-push review clean and recorded in the PR
- [ ] Plus the rows of `definition-of-done.md` for the areas this issue touches: <list them, e.g. Database, API>

## Notes
- **Size:** S / M / L (assumptions: ...)
- **Depends on:** #123 (must merge first)
- **Risk:** auth / tenancy / secrets / money / migrations / concurrency, or none
- **Model tier to implement:** standard | advanced
- **Branch / PR title:** `feat/booking-reschedule` / `feat(bookings): reschedule an appointment`
- AB#<id> (only when the repo uses Azure Boards, with an ID you were given; never invented)
```

## Labels

Use the repo's labels if it has them. Otherwise:
- **Priority:** `P0` (now: an outage, security issue or blocker), `P1` (this sprint), `P2` (next), `P3` (someday).
- **Type:** `feature`, `bug`, `chore`, `security`, `docs`, `spike`.
- **Area:** one per component, such as `area:api`, `area:web`, `area:infra`.

Never create a label unless the user agrees. Run `gh label list --limit 200` first and reuse what exists.

## Writing good acceptance criteria

- Observable from outside: a response code, a stored row, a log line, a message. Not "code is clean".
- One behaviour per criterion. Split "and" into two.
- Include the unhappy paths: invalid input, no permission, a timeout from a dependency, another tenant's data.
- Avoid numbers you can't measure. "p95 under 300 ms in the load test" beats "fast".

## Spikes

When the team can't size a task because something is unknown, plan a **spike**: a time-boxed investigation (half a day to two days) whose output is a decision or a short note, not production code. The follow-up tasks are sized after the spike.
