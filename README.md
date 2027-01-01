# Sandhata AI Skills

The Sandhata-wide standard library of **AI agent skills**, owned by the **AI Practice** and contributed to by every practice.

A *skill* is a folder with a `SKILL.md` file holding instructions, plus optional scripts, templates and reference files. The AI loads a skill only when a task matches its description, so a skill is how we teach any AI assistant to do a task *the Sandhata way*: once, consistently, for everyone.

All skills here use the open **Agent Skills** format, so one skill works in every supported tool:

| Tool | Supported surfaces | How you get the skills |
|---|---|---|
| **Claude** (Anthropic) | Claude Code (CLI, desktop, IDE), Claude.ai / Claude app | Plugin marketplace, or the install script; zip upload for Claude.ai |
| **OpenAI** | Codex (CLI, IDE, cloud), ChatGPT where skills are enabled | Install script (`.agents/skills`); zip upload for ChatGPT |
| **Cursor** | Cursor agent | Install script (`.cursor/skills`, or the shared `.claude/skills`) |
| **GitHub Copilot** | Copilot CLI, cloud/coding agent, VS Code agent mode | Install script (`.github/skills`, `~/.copilot/skills`) |

> **Mandatory for everyone at Sandhata:** the planning, generic coding and review skills (see the [catalogue](#skill-catalogue)). Install them whatever your stack. **Language-specific skills are optional**: add the ones for the stack you work on.

---

## Quick start

Clone once:

```bash
git clone https://github.com/sandhata-ai/sandhata-ai-skills.git ~/sandhata-ai-skills
```

Then pick your tool. Each tool's guide in [`docs/tools/`](docs/tools/) has the details.

### Claude Code: plugin marketplace (recommended)

Inside Claude Code:

```
/plugin marketplace add sandhata-ai/sandhata-ai-skills
/plugin install sandhata-skills@sandhata-ai-skills
```

You get updates with `/plugin marketplace update sandhata-ai-skills`. See [docs/tools/claude.md](docs/tools/claude.md).

### Any tool: install script

```bash
# Personal install: skills are available in every project
~/sandhata-ai-skills/scripts/install.sh --tool all --scope user

# Project install: copies the skills into a repo so the whole team gets them
~/sandhata-ai-skills/scripts/install.sh --tool all --scope project --target /path/to/your/repo
```

`--tool` takes `claude`, `codex`, `cursor`, `copilot` or `all`. User installs use symlinks by default, so `git pull` in the clone updates them. Project installs copy the files so they can be committed.

| `--tool` | User scope | Project scope |
|---|---|---|
| `claude` | `~/.claude/skills` | `.claude/skills` |
| `codex` | `~/.agents/skills` | `.agents/skills` |
| `cursor` | `~/.cursor/skills` | `.cursor/skills` |
| `copilot` | `~/.copilot/skills` | `.github/skills` |
| `all` | `~/.claude/skills` + `~/.agents/skills` | `.claude/skills` + `.agents/skills` |

`all` installs to two shared folders that between them cover all four tools: Claude, Cursor and Copilot read `.claude/skills`, and Codex and Copilot read `.agents/skills`. Copilot may list a skill twice when both folders exist. That's harmless, but you can install with `--tool copilot` alone if it bothers you.

### Claude.ai or ChatGPT (web/app)

```bash
~/sandhata-ai-skills/scripts/package_skills.sh   # writes dist/<skill>.zip
```

Upload the zip under the app's skills or capabilities settings. On Team and Enterprise plans, ask an org admin to provision the skill for everyone.

---

## Which model to use

Sandhata's [model policy](docs/model-policy.md) applies to planning, design, review and coding alike:
- **Advanced model** (Claude Opus or Fable, or the most capable OpenAI model) for **planning, design, every code review**, security analysis and complex or risky changes. If its quota is used up, a review [falls back](docs/model-policy.md#when-no-advanced-model-is-available) to a lower tier, may still approve, and names the model that ran it.
- **Standard model** (Claude Sonnet or equivalent) for well-specified, routine changes.
- **No hard token caps.** Control cost with the right tier, effort level and PR size (roughly 400 changed lines or fewer). The policy gives typical sizes to calibrate against.

Every skill declares its tier (`metadata.model-tier`). The repo ships agents that pin the model: `sandhata-reviewer` and `sandhata-planner` (advanced) and `sandhata-implementer` (standard), for Claude Code (`agents/`) and Copilot (`configs/copilot/agents/`), plus Codex profiles (`configs/codex/`). `install.sh` installs the agents. In Cursor and the web apps, pick the model yourself.

## Recommended hooks

Sandhata also recommends four **hooks**, commands each tool runs at fixed points whatever the model decides. One script covers Claude Code, Codex, Cursor and Copilot:
- **Session start:** load the Sandhata standards and repo context.
- **Before a tool runs:** block destructive commands, block reading secrets into the AI's context, run the secret scan before every commit and push, and block a push until a separate reviewer has approved the code.
- **After an edit:** format the file.
- **At the end of a turn** (Claude Code only): show what the turn used in tokens, and [log it on this machine](docs/hooks.md#token-use).

Install them per repository with `install.sh … --scope project --hooks`, or in Claude Code for all your own sessions with `scripts/install_hooks.py --user`. See [docs/hooks.md](docs/hooks.md) for the rules, the port for each tool, and their limits.

## Using a skill

Ask for the task as you normally would, for example *"review this PR"*, and the assistant loads the matching skill from its description. To be sure a skill is used, call it by name:

| Tool | List loaded skills | Call a skill explicitly | Pick the model tier | Step-by-step guide |
|---|---|---|---|---|
| Claude Code | `/skills` | `/sandhata-code-review …` | `sandhata-reviewer`, `-planner` or `-implementer` agents; `/model` | [claude.md](docs/tools/claude.md) |
| OpenAI Codex | `/skills` | `$sandhata-code-review …` | `codex --profile sandhata-advanced` or `sandhata-standard` | [openai-codex.md](docs/tools/openai-codex.md) |
| Cursor | Settings → Rules (Skills) | `/sandhata-code-review …` in Agent chat | the chat's model picker | [cursor.md](docs/tools/cursor.md) |
| GitHub Copilot / VS Code | `/skills` (VS Code agent mode), `/skills list` (CLI) | `/sandhata-code-review …` | agents drop-down (VS Code), `/agent` or `--agent=` (CLI) | [github-copilot.md](docs/tools/github-copilot.md) |

Each guide includes worked examples: reviewing a PR, and making a change followed by the mandatory pre-push review by a separate reviewer.

---

## What's in this repo

```
sandhata-ai-skills/
├── skills/                      # THE SKILLS: one folder per skill, each with SKILL.md
│   ├── sandhata-delivery-planning/ # plans and backlogs, with a plan template in assets/
│   ├── sandhata-solution-design/ #  design docs, ADRs, review checklist, diagrams
│   ├── sandhata-python/         #   SKILL.md + references/ + assets/ (the fuller example)
│   ├── sandhata-go/             #   the same shape for Go
│   ├── sandhata-rust/           #   the same shape for Rust
│   ├── sandhata-typescript/     #   the same shape for TypeScript, Node, React and Next.js
│   ├── sandhata-api-design/     #   OpenAPI setup per language, FastAPI and Postgres templates, contract check
│   ├── sandhata-access-control/ #   Postgres row-level security and FastAPI access checks in assets/
│   ├── sandhata-db-migrations/ #    Alembic templates, CI check, backfill and tests in assets/
│   ├── sandhata-cloud-deploy/   #   Terraform modules, plan check, deploy script and workflows in assets/
│   ├── sandhata-test-automation/ #  Playwright, Schemathesis and k6 templates in assets/
│   ├── sandhata-promptfoo-evals/ #   evals and red-teaming, with a starter suite in assets/_template/
│   ├── sandhata-docker-build/   #   Dockerfile, workflows and the Trivy gate in assets/
│   ├── sandhata-ci-efficiency/  #   CI workflow and change detection in assets/
│   ├── sandhata-review-before-push/
│   ├── sandhata-code-review/
│   └── sandhata-secure-ai-usage/
├── templates/skill-template/    # Copy this to start a new skill
├── scripts/
│   ├── install.sh               # Install skills for Claude / Codex / Cursor / Copilot
│   ├── validate_skills.py       # Lint every skill (CI runs this too)
│   └── package_skills.sh        # Zip skills for upload to Claude.ai / ChatGPT
├── .claude-plugin/              # Claude Code plugin + marketplace manifests
├── agents/                      # Claude Code agents that pin a model tier (reviewer, planner, implementer)
├── hooks/                       # Recommended hook script for all four tools (docs/hooks.md)
├── configs/
│   ├── copilot/agents/          # The same agents for GitHub Copilot (.agent.md)
│   ├── codex/                   # Codex profiles: sandhata-advanced, sandhata-standard
│   └── hooks/                   # Hook configs per tool, merged in by scripts/install_hooks.py
├── docs/
│   ├── tools/                   # Per-tool setup: claude, openai-codex, cursor, github-copilot
│   ├── authoring-guide.md       # How to write a good skill
│   ├── hooks.md                 # Recommended hooks and how each tool runs them
│   ├── governance.md            # Ownership, review, versioning, data rules
│   └── model-policy.md          # Which model tier for which work, and token budgets
├── AGENTS.md                    # Instructions for AI agents working IN this repo
├── CLAUDE.md                    # Points Claude at AGENTS.md
├── CONTRIBUTING.md
└── CHANGELOG.md
```

### Skill catalogue

**Mandatory: everyone at Sandhata installs these.**

| Skill | Area | Owner | What it does |
|---|---|---|---|
| [`sandhata-delivery-planning`](skills/sandhata-delivery-planning/SKILL.md) | Planning | AI Practice | Turns a goal, design or gaps list into a living plan: verifiable outcome, vertical-slice tasks with acceptance criteria and definition of done, sequence, sizes, risks, rollout; GitHub issues only when asked. Draft. |
| [`sandhata-solution-design`](skills/sandhata-solution-design/SKILL.md) | Design | AI Practice | Design docs and ADRs: real options and trade-offs, tenancy, threat model, privacy, failure modes, rollout and rollback, Mermaid diagrams that render on GitHub and Azure DevOps, and a design review checklist. Draft. |
| [`sandhata-review-before-push`](skills/sandhata-review-before-push/SKILL.md) | Generic coding | AI Practice | Agent-written code is reviewed by a separate reviewer subagent (advanced model), and every finding is fixed before the push |
| [`sandhata-secure-ai-usage`](skills/sandhata-secure-ai-usage/SKILL.md) | Generic coding | AI Practice | Guardrails for client data, secrets and confidentiality when using AI |
| [`sandhata-concise`](skills/sandhata-concise/SKILL.md) | Generic coding | AI Practice | As few tokens as the work needs: keep the context small, cap long output, combine calls, and answer first and short, with full prose for commits, PRs, reviews, docs and security warnings. Never by skipping tests or reviews. |
| [`sandhata-ci-efficiency`](skills/sandhata-ci-efficiency/SKILL.md) | Generic coding | AI Practice | Spends CI minutes carefully, above all on private repos: only the relevant checks per commit and PR, superseded runs cancelled, Docker builds and slow suites after merge, without dropping a safety check. Draft. |
| [`sandhata-code-review`](skills/sandhata-code-review/SKILL.md) | Review | AI Practice | Adversarial PR review: a short verdict summary plus inline comments, 100% coverage gate, secret and `.env` checks, Sandhata hardening checklist |

**Optional: install the ones for the stack you work on.**

| Skill | Stack | Owner | What it does |
|---|---|---|---|
| [`sandhata-python`](skills/sandhata-python/SKILL.md) | Python | AI Practice | Sandhata Python standard: toolchain (uv, ruff), code, errors, logging, config, testing, supply chain |
| [`sandhata-go`](skills/sandhata-go/SKILL.md) | Go | AI Practice | Sandhata Go standard: toolchain (gofmt, golangci-lint), modern Go, errors, slog, config, concurrency, testing with the race detector, supply chain. Draft. |
| [`sandhata-rust`](skills/sandhata-rust/SKILL.md) | Rust | AI Practice | Sandhata Rust standard: toolchain (clippy, cargo-deny), types and ownership, errors, tracing, config, async, no `unsafe` by default, testing, supply chain. Draft. |
| [`sandhata-typescript`](skills/sandhata-typescript/SKILL.md) | TypeScript, Node, React, Next.js | AI Practice | Sandhata TypeScript standard: toolchain (typescript-eslint, Vitest), strict types, schemas at every boundary, errors, pino, config, async, React and server actions, testing, npm supply chain. Draft. |
| [`sandhata-api-design`](skills/sandhata-api-design/SKILL.md) | HTTP APIs and webhooks | AI Practice | Contracts that clients can rely on, and calls that are safe to repeat: errors, paging, changing or retiring an endpoint, idempotency keys, webhooks in both directions, calling other APIs. An OpenAPI file for every service, with setup for FastAPI, TypeScript, Go and Rust. FastAPI and Postgres templates with tests, and a CI check that finds changes that break clients. **Recommended for every repo with an API.** Advanced tier. Draft. |
| [`sandhata-access-control`](skills/sandhata-access-control/SKILL.md) | Tenancy, roles, sessions | AI Practice | Who may see or change what, in which tenant, and how to prove it: one shared check, row-level security in Postgres with a CI check for gaps, sessions and API keys, staff access, FastAPI templates and tests for every route. Advanced tier. Draft. |
| [`sandhata-db-migrations`](skills/sandhata-db-migrations/SKILL.md) | Database schema and data changes | AI Practice | Change a live database without blocking it or breaking the release that's still running: expand and contract, safe Postgres operations, backfills, undoing. Alembic templates, a CI check for unsafe migrations, and tests that run each one up, down and up again. Advanced tier. Draft. |
| [`sandhata-cloud-deploy`](skills/sandhata-cloud-deploy/SKILL.md) | Terraform and Cloud Run | AI Practice | Infrastructure and deployment: safe plans and state, separate environments, CI sign-in without keys, approvals that hold, traffic moved in steps, rollback and restore. Terraform modules, a check for dangerous plans, a deploy script that goes back by itself, and GitHub workflows. Advanced tier. Draft. |
| [`sandhata-test-automation`](skills/sandhata-test-automation/SKILL.md) | Browser, API and load tests | AI Practice | Which test at which level, and how to run it safely: Playwright, Schemathesis and k6 templates that stay on a local address unless someone changes that on purpose, tenancy tests, a method for flaky tests, load tests with agreed targets. Draft. |
| [`sandhata-promptfoo-evals`](skills/sandhata-promptfoo-evals/SKILL.md) | LLM apps and agents | AI Practice | promptfoo eval suites and red-teaming: deterministic assertions first, calibrated graders, synthetic data, pinned promptfoo, CI release gates. Advanced tier for designing suites. |
| [`sandhata-docker-build`](skills/sandhata-docker-build/SKILL.md) | Containers | AI Practice | Hardened Dockerfile and a build pipeline that runs after merge: lint, build once, smoke test, Trivy gate before the push, SBOM and provenance, promotion by digest, weekly rescan. Draft. |

Recommended install, the mandatory set plus your stack (`--mandatory` needs `python3`):

```bash
# Name the language skills you need: sandhata-python, sandhata-go, sandhata-rust, sandhata-typescript
~/sandhata-ai-skills/scripts/install.sh --tool all --scope user --mandatory --skill sandhata-go --skill sandhata-rust
```

Does the repo serve an HTTP API? Add `--skill sandhata-api-design`.

The Claude Code plugin installs every skill. Optional skills cost nothing until a task matches them. For Claude Code and Copilot, `install.sh` also installs the `sandhata-planner` agent (read-only: enforced by tool restrictions in Claude Code, by instruction in Copilot), which runs planning and design on an advanced model. In Codex and Cursor, pick the most capable model before planning or designing.

Keep this table up to date in every PR that adds or changes a skill.

---

## Contributing a skill (all practices)

1. Copy the template: `cp -r templates/skill-template skills/sandhata-<your-skill>`.
2. Fill in `SKILL.md` by following the [authoring guide](docs/authoring-guide.md).
3. Run `python3 scripts/validate_skills.py`.
4. Add the skill to the catalogue table above and to [CHANGELOG.md](CHANGELOG.md).
5. Open a PR. The owning practice and the AI Practice both review it.

The full process is in [CONTRIBUTING.md](CONTRIBUTING.md), and the rules are in [docs/governance.md](docs/governance.md).

## The non-negotiables

- **Skill names start with `sandhata-`**, are lowercase and hyphenated, and match their folder name.
- **No client names, client data, credentials or confidential material** in any skill. Skills are plain text and get copied onto many machines.
- **Use the standard format only.** Don't add tool-specific features unless you also document a fallback, so the skill keeps working in all four tools.
- **Every skill has an owning practice** recorded in its frontmatter `metadata.owner`.
- **No agent pushes code on its own review.** A reviewer subagent on a different (preferably advanced) model reviews it first, and every finding is fixed (`sandhata-review-before-push`). The [recommended hooks](docs/hooks.md#the-review-gate) enforce this by blocking the push until the reviewer has approved.
- **Every skill declares a model tier** (`metadata.model-tier`). Reviews and planning use the advanced tier. A review falls back to a lower one only when no advanced model is available.

## Support

Questions or proposals: open an issue in this repo, or contact the AI Practice.

## Licence

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Contributions are accepted under the same licence.
