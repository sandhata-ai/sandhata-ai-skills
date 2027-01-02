# Model selection policy

**Rule:** use the most capable model available for work where judgement matters, such as **planning, design, review, security analysis and complex coding**. Use a standard model for routine, well-specified work. This applies across every skill and every tool.

## Tiers

| Tier | Use for | Claude | OpenAI | Effort / reasoning |
|---|---|---|---|---|
| **Advanced** | Planning and estimation; solution design and ADRs; **all code reviews**; security and threat analysis; debugging unclear failures; complex or cross-cutting changes (auth, tenancy, concurrency, migrations, money); prompt, guardrail and eval design | Opus or Fable (`opus`, `fable`) | The organisation's most capable reasoning model | high (Claude `high`/`xhigh`, Codex `model_reasoning_effort = "high"` or `"xhigh"`) |
| **Standard** | Well-specified coding with a clear plan; writing tests for a defined behaviour; docs and README updates; refactors inside one module; config and dependency bumps; running and fixing lint or format | Sonnet (`sonnet`) | The organisation's standard model | medium |
| **Light** (optional) | Mechanical, low-risk tasks: renames, formatting, summarising logs, boilerplate | Haiku (`haiku`) | A small or fast model | low |

When unsure, **go up a tier**. A wrong plan or a missed review finding costs far more than the extra tokens.

**Escalate mid-task** from standard to advanced when the work turns out to touch auth, tenancy, secrets, money, data migrations or concurrency, when tests fail for reasons that aren't obvious, or when the plan no longer fits.

## Tier of each skill

Every skill declares its tier in `metadata.model-tier`:

| Skill | Tier | Notes |
|---|---|---|
| `sandhata-code-review` | advanced | Reviews are adversarial and security-relevant. A lower tier only as a [fallback](#when-no-advanced-model-is-available). |
| `sandhata-python` | adaptive | Advanced for design-level, cross-cutting or risky changes; standard for routine, well-specified changes |
| `sandhata-go` | adaptive | As for Python; concurrency, `unsafe` and cgo are advanced |
| `sandhata-rust` | adaptive | As for Python; concurrency, `unsafe`, FFI and public API design are advanced |
| `sandhata-typescript` | adaptive | As for Python; server actions that change data, concurrency and a library's public types are advanced |
| `sandhata-secure-ai-usage` | adaptive | Follows the tier of the task it guards |
| `sandhata-review-before-push` | adaptive | The author runs at its own tier. The reviewer subagent runs on the advanced tier, or on a lower one as a [fallback](#when-no-advanced-model-is-available). |
| `sandhata-delivery-planning` | advanced | Pins `model: opus`. Delegates to the `sandhata-planner` agent (read-only: enforced in Claude Code, by instruction in Copilot) when not on an advanced model. |
| `sandhata-solution-design` | advanced | Pins `model: opus`. Same delegation as planning. |
| `sandhata-api-design` | advanced | Pins `model: opus`. A mistake charges a customer twice, or breaks clients that we can't update. A lower tier only for one new optional field. |
| `sandhata-access-control` | advanced | Pins `model: opus`. A mistake shows one customer another customer's data. A lower tier only for one more route on the existing check. |
| `sandhata-db-migrations` | advanced | Pins `model: opus`. A mistake blocks a live database or loses data, and can't always be undone. A lower tier only for one new nullable column. |
| `sandhata-cloud-deploy` | advanced | Pins `model: opus`. A mistake deletes data, opens a system to the internet or takes production down. A lower tier only for one plain setting of one service. |
| `sandhata-test-automation` | adaptive | Standard for adding tests to a working suite; advanced for a test strategy, load test design and results, auth, tenancy or money, and hard flaky tests |
| `sandhata-promptfoo-evals` | advanced to design suites, standard to run them | Pins `model: opus`, so running it by name in Claude Code uses Opus. Run an existing suite on a standard model. |
| `sandhata-docker-build` | adaptive | Standard for template use and base image bumps; advanced for publish permissions, signing, the scan gate or a vulnerability exception |
| `sandhata-ci-efficiency` | adaptive | Standard for routine workflow edits; advanced for required checks, permissions, secrets or whether a safety check runs |

## When no advanced model is available

A review doesn't wait for quota. If the quota of every advanced model is used up, or the plan doesn't include one, the review runs on the next tier down that is available, at high effort:
- It is a full review, and **it may approve**, whatever the change touches.
- **It names the model that ran it, and why it fell back**, in the review and in the PR's review record. So a human reviewer can decide to look closer, or to have it repeated.
- Cost and speed are no reasons to fall back, and neither is a tool that can't switch models by itself: then the user starts the review on an advanced model. A lower-tier review without a valid reason is preliminary and doesn't approve.
- Nobody approves their own code. The fallback reviewer is a fresh subagent or session too.

This covers code reviews, before a push and on a PR. A lower-tier model misses more, so for a change to sign-in, tenancy, money, secrets or migrations, consider a second review once the quota is back. That is advice and doesn't hold up the merge.

| Tool | How to fall back |
|---|---|
| **Claude Code** | Ask for the `sandhata-reviewer` agent on the other advanced model (Opus or Fable) if you have it, otherwise on Sonnet, and give the reason. A model named when the agent is started takes precedence over the one in its definition. Don't use `/sandhata-code-review` for this: it switches to Opus. |
| **GitHub Copilot** | Start the review in a new chat, with the best model that is left in the model picker, and give the reason. |
| **OpenAI Codex** | `codex --profile sandhata-standard -c model_reasoning_effort="high"`, in a new session. Give the reason. |
| **Cursor, web apps** | A new chat on the best model that is left. Give the reason. |

## How each tool applies the policy

A `SKILL.md` can't force a model in every tool, so the policy works in three ways:

1. **Agent definitions that pin a model.** This repo ships `sandhata-planner` and `sandhata-reviewer` (advanced) and `sandhata-implementer` (standard) for Claude Code and Copilot. They run on the model they name, unless you start them on another one.
2. **Skill frontmatter** (Claude Code): `model` and `effort` in `SKILL.md` apply when you run the skill by name (`/sandhata-code-review`).
3. **Instructions in each skill:** an advanced-tier skill tells the assistant to hand the work to an advanced-model agent when it isn't running on one. If it can't, it says so at the top of its output (a review: in the last line of its summary).

| Tool | How to get the right model |
|---|---|
| **Claude Code** | Plugin or `install.sh --tool claude` installs the agents in `agents/` (`model: opus`). Run reviews with `/sandhata-code-review` or ask for the `sandhata-reviewer` agent. For day-to-day work, `/model opusplan` uses Opus while planning and Sonnet while implementing. |
| **GitHub Copilot** | `install.sh --tool copilot` installs `sandhata-*.agent.md` (`.github/agents/` at project scope, `~/.copilot/agents/` at user scope) with a `model` field (honoured in VS Code and Copilot CLI; the cloud agent ignores it and uses its default). Pick the agent from the agents menu. Replace the model names in the files with the ones your Copilot plan offers. |
| **OpenAI Codex** | Copy `configs/codex/sandhata-advanced.config.toml` and `sandhata-standard.config.toml` to `~/.codex/`, set the model names, then run `codex --profile sandhata-advanced` for planning and reviews (Codex 0.134 or later; profiles aren't supported in the IDE extension yet). |
| **Cursor** | There's no file-level model control. Choose the most capable model in the chat's model picker for planning and review. The skills remind you when they're running on a lower tier. |
| **Claude.ai / ChatGPT** | Pick the advanced model in the model selector before you start planning or review work. |

## Subagents: independent review before every push

Code generated by an agent is **always reviewed by a separate subagent before it's pushed** (skill: `sandhata-review-before-push`):
1. The author agent writes the code and passes the self-checks (format, lint, tests, 100% coverage, secret scan).
2. A **reviewer subagent** on a **different model, preferably advanced** (`sandhata-reviewer`, Opus at high effort) reviews the diff adversarially and reports findings back to the author. It doesn't edit code or post to GitHub.
3. The author fixes every BLOCKER and MAJOR, and sends the whole change for another review, for up to 3 rounds. After a break, a fresh reviewer is often cheaper than the same one ([why](#what-reviews-cost)). If it's still not clean, escalate to the planner or a human and don't push.
4. The author pushes and records the review in the PR. The normal PR review still follows.

Where the [Sandhata hooks](hooks.md#the-review-gate) are installed, the push is blocked until the reviewer has recorded its approval.

Use subagents elsewhere where they help: a **planner** subagent (advanced) for non-trivial work before coding starts, and **standard-tier** subagents for broad searches or side tasks, so only their summaries reach the main context. Don't use subagents for a handful of quick steps you can do directly.

Where a tool has no subagents (Cursor, the web apps), run the reviewer as a **separate chat on the most capable model** and paste the findings back.

## Where the tokens go

An agent sends the whole conversation again with every call, so a small context saves far more than short answers. In 7 days of Claude Code sessions on one of our machines (about 13,600 calls, mostly Opus), this was the cost at list price:

| Part | Share |
|---|---|
| Storing new context: tool output, files, instructions, and sessions stored again after their cache expired | 47% |
| Reading the conversation again | 31% |
| Output, mostly thinking and tool commands | 21% |
| Chat text, part of the output (estimated) | under 1% |

So `sandhata-concise` is mainly about context. No session had loaded it in that week, so the session-start hook now gives its core rules to every session ([hooks](hooks.md)).

**Measured for 0.23.0:** three tasks in a made-up repository, five runs each with 0.22.5 and with 0.23.0, on Opus 5.6 in Claude Code, each in a new session. All 30 runs gave the right result. No run loaded the skill itself, so this is the effect of the rules from the session-start hook.

| Task | Median cost before | After | Change |
|---|---|---|---|
| Find what decides a setting | $0.249 | $0.159 | -36% |
| Find the cause in a log of 24,000 lines | $0.144 | $0.111 | -23% |
| Fix a small bug with failing tests | $0.127 | $0.128 | none |

These are small tasks. We haven't measured long sessions, other models or other tools.

### What reviews cost

In the same kind of count for reviews alone (192 reviewers in 7 days, $671 at list price), half of the cost came from second and later rounds. About 40% of that half was for storing old context again: after about 5 minutes without a call, a subagent's context is no longer in the cache, and the next round pays for all of it, typically about 210,000 tokens. Such a round cost $1.91 (median), and one that started sooner $0.34. Not all of that difference is the cache, because the expensive rounds also did more work. We estimate that fresh reviewers would have saved 8 to 17% of the cost of all reviews.

Since 0.25.0:
- **The author picks the reviewer for the next round by age and size of context** (`sandhata-review-before-push`, step 4). Every round still covers the whole change.
- **The reviewer prints less:** large diffs file by file, and only failures and summaries from tests and scans (`sandhata-code-review`, step 1).
- **The Claude Code reviewer has fewer tools:** shell, reading, searching, skills and web pages. Without the descriptions of all other tools, it started with about 18,700 tokens instead of 42,700 in our test. It can't use a browser or connected services.

**Measured for 0.25.0:** reviews of a made-up billing service with about 280 changed lines and a lockfile, four runs each with 0.24.0 and with 0.25.0, on Opus 5.6. We planted eight errors for the first review. In the second round, two reported errors were fixed wrongly, and a third was missing from the findings of the first round. All 16 reviews found all planted errors.

| Review | Median cost before | After | Change |
|---|---|---|---|
| First round | $0.67 | $0.57 | -14% |
| Second round after a break: the same reviewer with 217,000 tokens of context before, a fresh one after | $1.67 | $0.49 | -71% |

- **More files that are easy to skip:** three more first rounds with 0.25.0 had a malicious line in a vendored file and a wrong value in a generated one. All three found both, but mostly with a script of their own, and without reading the files in full. Since 0.25.1 they have to read such a file if they can't compare it with its source. We tested this with a bad line that has the same structure as the lines around it, three runs each. All six reviews found it, so the test shows more reading, not better detection: with 0.25.1, all three read every line of the two files, at a median cost of $0.65 instead of $0.57.
- **How we calculated:** from the tokens of each run, at the prices for subagents and with nothing in the cache at the start. The second-round runs used slightly earlier wording of the skills; one more run with nearly final wording cost $0.54 and found everything.
- **Limits:** this is one small project, and the hand-written part of each diff was under 400 lines. In 7 of the 11 first rounds, the reviewer first asked for the whole diff with the lockfile, which the tool cut off, and then read it in parts. A larger change costs a fresh reviewer more to read, so expect smaller savings there. First rounds took about 20 seconds longer. A second round without a break stays with the same reviewer, and is as cheap as before.

## Concise output

Short answers save output tokens and reading time. Sandhata makes this **mandatory** with its own skill plus each tool's built-in setting, rather than a third-party plugin:

| Tool | Setting (in addition to the `sandhata-concise` skill) |
|---|---|
| Claude Code | `"outputStyle": "Concise"` in `~/.claude/settings.json` (merge in `configs/claude/settings.concise.json`), or `/config` → Output style → Concise. Admins can push it through managed settings. |
| OpenAI Codex | `model_verbosity = "low"` in `~/.codex/config.toml` or the Sandhata profiles. It applies to GPT-5-family models only. |
| Cursor | A team or project rule with `alwaysApply: true` pointing to `sandhata-concise` |
| GitHub Copilot | One line in `.github/copilot-instructions.md`: "Follow the sandhata-concise skill." |

**Why not Caveman?** [Caveman](https://github.com/JuliusBrussee/caveman) is a popular terse-output skill. We reviewed v5.1.0 (Apache-2.0) and don't make it mandatory:
- **Small saving.** Its own published numbers (median of 10 runs, measured on its 3.1.0 rules) show `/caveman` uses about 3% fewer output tokens than a plain "answer concisely" instruction. Output is a small share of agent cost, and some users measured no net saving or a loss.
- **More than a prompt.** The plugin runs Node hooks on every prompt and at session end (reading the transcript). The headline install (`npx @caveman-ai/cli`) puts a local proxy in front of all model traffic and enables telemetry by default.
- **Conflicts with our review standard.** `/caveman-review` writes one-line comments, but `sandhata-code-review` requires a scenario and a fix for each finding. Also, `/caveman-commit` defaults to subject-only commits and omits AI attribution unless a repo rule requires it.
- **Supply chain.** It has a single maintainer and ships releases days apart (v4.2.0, v5.0.0 and v5.1.0 within nine days).

Individuals may still **pilot** it with the skill only, pinned to a reviewed tag. The `npx skills add` route installs the default branch, so copy the skill from the tag instead:

```bash
git clone --depth 1 --branch v5.1.0 https://github.com/JuliusBrussee/caveman /tmp/caveman
cp -R /tmp/caveman/skills/caveman ~/.claude/skills/   # or ~/.agents/skills, ~/.cursor/skills, ~/.copilot/skills
```

Avoid the CLI and proxy, the `curl | bash` installer, Caveman Cloud and `/caveman-commit` / `/caveman-review`. Never use it with client data routed through its cloud features.

## Token budgets (recommendations, not hard limits)

We **don't set a hard token cap per operation**. The tools can't enforce one consistently. Where a cap does exist (an API `max_tokens`, a turn limit), hitting it cuts the work off part-way, and a review that stops half-way is worse than no review, because it looks complete. Keep cost under control with the levers below instead.

| Lever | How |
|---|---|
| **Pick the right tier** | The table above. Most cost comes from using an advanced model for routine work, or from rework after a poor plan. |
| **Effort / reasoning level** | Advanced work: `high` (or `xhigh` for security reviews and large plans). Standard work: `medium`. Light: `low`. Set it per skill or agent (`effort:` in Claude Code, `model_reasoning_effort` in Codex profiles). |
| **Size the work, not the tokens** | Keep PRs to roughly **400 changed lines** or fewer. Above that, review quality drops for people and models alike, so the review skill asks for the PR to be split. Plan in vertical slices that each fit in one PR. |
| **Scope the context** | Point the assistant at the relevant folders, the diff and the linked issue rather than the whole repo. Skills load detail from `references/` only when needed. |
| **Hand work to agents** | Broad searches and side tasks go to a standard-tier agent, which returns a summary. Only that summary enters the advanced model's context. |
| **Watch usage** | In Claude Code, the [token line](hooks.md#token-use) shows what each turn used, and which model did what. `usage-report` adds it up by model, role and skill. Track spend per team monthly (the Claude, OpenAI and GitHub admin consoles show usage). Investigate a task type when its cost keeps exceeding the typical figures below. |

**Typical spend to calibrate against.** These are starting points for spotting outliers, not limits. The AI Practice will refine them from real usage after the first month.

| Operation | Tier | Typical size |
|---|---|---|
| Review of a PR of 400 changed lines or fewer | advanced, high | one review pass. Split the PR rather than run one very long review. |
| Plan for one feature or epic | advanced, high | one planning session ending in a written plan or issues |
| Routine change of one issue's scope | standard, medium | one session. If it needs several restarts, the plan was unclear: go back to planning on the advanced tier. |
| Mechanical change (rename, bump, format) | light or standard, low | a few turns |

When a task is running far beyond its typical size, **stop and re-plan** rather than letting it continue. Long, drifting sessions are the main source of wasted tokens.

## Cost and access

- Advanced models cost more per token. The policy limits them to the work where they pay for themselves. Routine implementation goes to the standard tier.
- If your plan doesn't include an advanced model, use the best one you have. The skills still apply, and reviews [state which model ran them](#when-no-advanced-model-is-available).
- Model names change. The tier names in this policy stay fixed, and the AI Practice updates the mappings above and in `agents/` and `configs/`.
