# Sources

All text in this skill is original. The sources below were read for ideas, and each idea was rewritten for Sandhata. Proprietary material was read for ideas only.

## Tool design modes, plugins and skills
- **Anthropic `feature-dev` plugin** (github.com/anthropics/claude-plugins-official, Apache-2.0): explore the codebase before designing, a clarifying-questions phase never skipped, several architecture options from deliberately different stances (minimal, clean, pragmatic) with a recommendation, read-only design agents, no implementation without approval.
- **Anthropic `code-modernization` plugin** (same repo, Apache-2.0): an adversarial architecture critic (real domain seams, unstated NFRs, one failure traced end to end, ranked findings and "the one thing to change"), versions looked up and dated rather than remembered, review content treated as data.
- **obra/superpowers `brainstorming` and `writing-plans`** (MIT): size the design to the work, look before you ask, one high-value question at a time with defaults stated aloud, 2 or 3 real approaches before any write-up, anti-goals, a builder check by a fresh reader, and a hard gate before building.
- **OpenAI skills `security-threat-model` and `define-goal`** (github.com/openai/skills, Apache-2.0): threat models grounded in repo evidence, stating what attackers can't do, an assumption check-in before finalising, a conservative Mermaid subset; measurable goals with evidence and thresholds.
- **OpenAI ExecPlans** (OpenAI cookbook, MIT): self-contained documents, decision logs, idempotence and recovery.
- **Cursor Plan Mode** (cursor.com blog): research, clarify, an editable plan saved to the workspace; revise the plan rather than patching a bad build.
- **GitHub Copilot Plan agent and custom agents** (VS Code docs; microsoft/vscode-copilot-chat, MIT): discovery, alignment and refinement loops, options with a recommendation, read-only enforced by tool restrictions rather than instructions.
- **github/awesome-copilot `adr-generator`** and **wshobson/agents ADR, C4 and threat-modelling skills** (MIT): when to write an ADR and when not to, immutable numbered ADRs with an index, consequences and rejected alternatives, STRIDE per component.

## Standard formats
- Michael Nygard, *Documenting Architecture Decisions* (2011): the ADR format.
- MADR 4.0 (adr.github.io/madr, MIT or CC0): decision drivers, considered options and confirmation.
- C4 model (c4model.com, CC BY 4.0): diagram zoom levels; context and container are enough for most teams.
- arc42 (CC BY-SA 4.0, ideas only): cross-cutting concepts, quality scenarios, risks and technical debt.
- STRIDE (Microsoft threat-modelling guidance).
- Malte Ubl, *Design Docs at Google*: goals and non-goals, alternatives considered, cross-cutting concerns, mini docs.
- Mermaid support documentation for GitHub and Azure DevOps.

## Sandhata
- `sandhata-code-review/references/hardening-checklist.md`: the areas the design review checklist mirrors.
- `docs/model-policy.md` and the `sandhata-planner` agent: advanced tier for design.
