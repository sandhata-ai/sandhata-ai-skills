# Sources

All text in this skill is original. The sources below were read for ideas, and each idea was rewritten for Sandhata.

## Tool planning modes and skills
- **Claude Code plan mode** and best-practices guidance (code.claude.com docs): plan before editing, approval gate, interview the user until a spec is possible, have a separate agent check the result against the spec.
- **Anthropic `feature-dev` plugin** (github.com/anthropics/claude-plugins-official, Apache-2.0): discovery, parallel exploration, a clarifying-questions phase never skipped, several architecture options with a recommendation, no implementation without approval.
- **OpenAI Codex Plan mode** (github.com/openai/codex, Apache-2.0): explore before asking, separate discoverable facts from preferences, ask with options and a recommended default, record unanswered defaults as assumptions, "decision complete" plans, no "should I proceed?" filler.
- **OpenAI ExecPlans / PLANS.md** (OpenAI cookbook, MIT): self-contained plans a newcomer can follow, living sections (progress, surprises, decision log, retrospective), observable acceptance, idempotent steps with rollback, prototype milestones.
- **OpenAI skills `define-goal`** (github.com/openai/skills, Apache-2.0) **and `notion-spec-to-implementation`** (same repo, MIT, Notion Labs): measurable outcomes with evidence and a stop condition; tasks of one to two days with acceptance criteria and dependencies, linked both ways to the spec.
- **Cursor Plan Mode** (cursor.com blog): research, clarify, an editable plan saved to the workspace for the team and later agents; revert and fix the plan instead of patching a bad build.
- **GitHub Copilot Plan agent** (VS Code docs): research, clarify, plan with verification steps, review and comment on the plan before implementation, a stronger model for planning than for implementation.
- **obra/superpowers `brainstorming`, `writing-plans`, `executing-plans`** (MIT): triage by size, one question at a time only when it changes the build, explicit interfaces between tasks, review focus for likely untested failures, no placeholders, self-review, a progress ledger that survives context loss, and explicit execution hand-off.

## Sandhata
- Sandhata's own rule: don't rely on a tool's plan mode as a write barrier, because shell commands can still change files in some tools.
- The `sandhata-planner` agent and `docs/model-policy.md`: advanced tier for planning, vertical slices of about 400 lines, model tier per task, issues only when asked.
- `sandhata-code-review` and `sandhata-python`: the definition of done (100% coverage, no secrets, docs and config updated, evals for prompt changes, pre-push review).
- Issue format from an internal product hardening backlog (Why / What to build / Current state / To do / Done when).
