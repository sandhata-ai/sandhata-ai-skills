# Changelog

This file records every notable change to the skills library. Versions follow [Semantic Versioning](https://semver.org/). The library version lives in `.claude-plugin/plugin.json`.

## [0.25.2] - 2027-01-02

### Fixed
- `sandhata-code-review` 0.5.2: if a generated or vendored file can't be compared with its source, and its changed lines are too many to read or it's a binary, that's a MAJOR finding. So the verdict is "changes requested". Before, the skill said not to approve, but named no verdict. For a removed file, the reviewer checks that nothing uses it any more.

## [0.25.1] - 2027-01-02

### Fixed
- `sandhata-code-review` 0.5.1: if a generated or vendored file can't be compared with its source, the reviewer reads every changed line of it, and doesn't approve if it's too long to read. A script that looks for unusual lines doesn't replace that. Lockfiles are checked separately, by script. The report names what was neither checked nor read.
- `docs/model-policy.md`: how large the test diffs of 0.25.0 were, and how the reviewers read them.

## [0.25.0] - 2027-01-02

### Changed
- `sandhata-review-before-push` 0.4.0: clear limits for when a fresh reviewer does the next round instead of the same one. It gets every earlier finding, checks each in the code, and still reviews the whole change. Fixes go back in one go.
- `sandhata-code-review` 0.5.0: read large diffs file by file, and show only failures, skipped tests and summaries of tests and scans. Lockfiles, generated files and vendored code are either checked by a named command or read.
- The `sandhata-reviewer` agent for Claude Code has only the tools that a review needs, so it starts with less than half of the context. It no longer has a browser or connected services.

### Added
- `docs/model-policy.md` shows what reviews cost, and what these changes save in a test with planted errors.

## [0.24.0] - 2027-01-02

### Added
- The token line shows every model of the turn with who used it (the session itself or which subagent), its cost and its share of the total. Before, it only listed the names of the models.
- The log records tokens and price per role, and `usage-report` has a table by role.

### Fixed
- `docs/model-policy.md`: the figures for where the tokens go now cover exactly 7 days. Before, they also counted older parts of sessions that were still in use. The conclusion is the same.

## [0.23.0] - 2027-01-01

### Added
- The session-start hook gives every session the core rules of `sandhata-concise`: keep the context small, cap long output, combine calls, answer short, and never skip tests or reviews to save tokens.
- `docs/model-policy.md` shows where the tokens go, and what this release saves in three measured tasks.

### Changed
- `sandhata-concise` 0.2.0: it now covers the whole token use, above all the size of the context, and not only the length of chat replies.
- `sandhata-review-before-push` 0.3.2: prefer a fresh reviewer, with the earlier findings, over one with a large context that has been idle for long.
- CI also runs the tests of the secret scan on Windows.

## [0.22.5] - 2027-01-01

### Fixed
- The secret scan also reads binary and other hidden files whose name isn't valid UTF-8 or, on a Mac, has an accent stored as a separate character. Before, it skipped them without a word. Messages show a byte that isn't UTF-8 as `\xe9`.
- If git can't find such a file by its name, as on Windows, the scan names it as not scanned.
- `--all` also reads files whose name isn't valid UTF-8.

### Changed
- `sandhata-code-review` 0.4.8: the secret scan as above.

## [0.22.4] - 2026-12-31

### Fixed
- When the time for hidden files runs out, the warning of the secret scan names only files that may still have unscanned lines. It names both size limits.
- The old version of a changed hidden file counts too, with a limit of 60 MB of its own. Before, a very large file that became small could take long to scan.

### Changed
- `sandhata-code-review` 0.4.7: the secret scan as above.

## [0.22.3] - 2026-12-31

### Fixed
- The secret scan keeps its limit of 10 seconds for binary and other hidden files also inside one large file. Before, a 20 MB file made of line breaks took 25 seconds.
- Its warning says that a file was not fully scanned, and names both limits. Before, it said "too large" also when the time ran out.

### Changed
- `sandhata-code-review` 0.4.6: the secret scan as above.

## [0.22.2] - 2026-12-31

### Fixed
- The review gate no longer checks the wrong repository after `env -C`, `sudo -D`, `builtin cd`, `eval 'cd …'` or a `popd` without `pushd`. It follows `builtin cd`; for the others it refuses the push and says how to write it.
- The secret scan reads files that `.gitattributes` marks with `-diff`, such as lock files, and binary files, up to 20 MB and 10 seconds for each commit or push. It names what it skipped. A `textconv` setting or an added line that looks like a diff header no longer hides anything from it.
- The guard sees the command behind `env -a name`, `builtin`, `coproc`, `trap --`, `function f { … }` and shortened options such as `env --chd`.

### Changed
- `sandhata-code-review` 0.4.5: the secret scan covers the files above.

## [0.22.1] - 2026-12-31

### Fixed
- The guard and the secret scan read text as UTF-8 on every system. Before, a command with a character such as a curly quote could go unchecked on Windows, and a changed file in another encoding stopped the secret scan.
- The guard sees the command behind more options of `sudo` and `env`. Before, `sudo --chdir /srv cat .env` could read the file.
- The secret scan finds a secret after an unusual line break, and an `.env` file in a folder with a name such as `café`.
- Env files in the list: `sudo -D`, `sudo -i`, `env -C` and `builtin cd` count as a change of directory, so a relative path isn't allowed there. Harmless commands such as `cat deploy/config/api.dev.env | grep -C 2 LOG` are no longer refused.
- `install_hooks.py` stops at a read-only config file, instead of replacing it.

### Changed
- `sandhata-code-review` 0.4.4: the secret scan reads files in any encoding.

## [0.22.0] - 2026-12-31

### Added
- `.sandhata/allowed-env-files`: a repository can list env files that it commits on purpose, without secrets. The hooks and the secret scan then allow them, and scan their contents more strictly. Reading a listed file works once the list is on the default branch, so an agent can't list one for itself. See [the docs](docs/hooks.md#env-files-that-a-repository-keeps-on-purpose).

### Fixed
- GitHub Copilot also reads `.claude/settings.json`. On Windows, or without `python3`, our hook failed there, and Copilot then denies every command. The hook command now works in PowerShell too, never fails, and steps aside for Copilot. Re-run `install_hooks.py` with `--user` first if you use the hooks for yourself, or you see some output twice, and then in each repository that has them.

### Changed
- In Claude Code, the guard blocks through its JSON answer instead of exit code 2. If the guard itself breaks, you see a message.
- CI runs the hook commands on Windows as well.
- `sandhata-code-review` 0.4.3: knows the list of allowed env files.

## [0.21.0] - 2026-12-31

### Added
- `install_hooks.py --user` turns the hooks on for one person in every Claude Code session, and `--user --remove` turns them off again. In a repository with its own hooks, the personal ones stand back, so nothing shows twice; only the guard always runs. See [the docs](docs/hooks.md#for-yourself-in-every-session-claude-code).
- Outside a repository, the token log goes to `~/.sandhata/local/`.

### Fixed
- The token log no longer lists a skill again for a later turn, when a forked subagent copies the message that loaded it. A line of an unexpected shape in the transcript is skipped, and no longer stops the counting for that session.
- Compactions that overlap keep their own model and price.
- `install_hooks.py` replaces a config file in one step, so a failed write no longer leaves it empty.

### Changed
- `sandhata-code-review` 0.4.2, `sandhata-review-before-push` 0.3.1 and the reviewer agents: the reviewer also finds the approval script in the home folder.

## [0.20.0] - 2026-12-31

### Added
- A hook for Claude Code that shows what each turn used in tokens, with the models and an estimate at list price. It reads the session's transcript, so the report itself costs no tokens. It also keeps a log in `.git/sandhata/`, with figures, model and skill names and no content, and `usage-report` adds that up by model and by skill. See [token use](docs/hooks.md#token-use). Re-run `install_hooks.py` in a repository to get it.

### Changed
- `sandhata-code-review` 0.4.1: clearer order of two sentences in the posting guide.

## [0.19.0] - 2026-12-31

### Changed
- `sandhata-code-review` 0.4.0 and `sandhata-review-before-push` 0.3.0: when no advanced model is available (its quota is used up, or the plan has none), a review falls back to the next tier down **and may approve**. Before, such a review was preliminary, and the approval had to wait. Any other review on a lower tier stays preliminary, and nobody approves their own code.
- Every review now names the model that ran it, and a fallback also gives the reason. The reviewer agents for Claude and Copilot, the README and the [model policy](docs/model-policy.md#when-no-advanced-model-is-available) say the same.
- The hardening checklist: an internal user ID in a log line is no longer a finding, unless its value is itself personal.

## [0.18.1] - 2026-12-31

### Fixed
- `sandhata-code-review` 0.3.9: reviews of small changes often skipped the hardening checklist, so Sandhata's own rules had no effect there. Every review now opens the checklist together with the diff, and a short table in `SKILL.md` maps each kind of change to the sections to check. A review that can't open the checklist is marked as preliminary and doesn't approve. The Claude and Copilot reviewer agents say the same.
- The hardening checklist now says that the rule on unmasked IDs in logs means personal identifiers. An order, tenant or request ID isn't a finding.

## [0.18.0] - 2026-12-31

### Added
- `sandhata-api-design` 0.2.0: every repository that serves an HTTP API keeps an `openapi.json`, generated from its code. `references/openapi-setup.md` explains the setup, what generated files get wrong, and how to start in an existing service. Tested samples for TypeScript (Fastify), Go (huma) and Rust (axum) in `assets/openapi/`.

### Changed
- `sandhata-code-review` 0.3.8: a PR that changes what clients of an API see also updates the OpenAPI file. An existing service without one gets a follow-up task, not a blocked PR.
- `sandhata-python` 0.4.5, `sandhata-typescript` 0.1.2, `sandhata-go` 0.1.2 and `sandhata-rust` 0.1.2: setting up a new service includes the OpenAPI file. The TypeScript `prettierignore` leaves it out of formatting.
- The README recommends `sandhata-api-design` for every repo with an API.

## [0.17.0] - 2026-12-31

### Added
- `sandhata-api-design` 0.1.0 (optional, advanced tier, draft): HTTP APIs and webhooks. It covers errors, paging, values, what breaks clients and how to retire something, requests that are safe to repeat, receiving and sending webhooks, calling other companies' APIs, and finding out why something happened twice or an event is missing. Templates for FastAPI and Postgres: one error shape, idempotency keys, cursors, a webhook inbox, and an outbox that signs, retries and refuses private addresses, all with tests. A CI check compares the OpenAPI file with the main branch, using oasdiff. The sources are listed in `references/sources.md`. All the text is original.

### Changed
- `sandhata-code-review` 0.3.7: the hardening checklist has three new items, for payments or orders that can happen twice, changes that break clients, and lists without a maximum.
- `sandhata-solution-design` 0.1.1, `sandhata-test-automation` 0.1.2 and `sandhata-access-control` 0.1.2 point to the new skill.

## [0.16.0] - 2026-12-30

### Added
- `sandhata-cloud-deploy` 0.1.0 (optional, advanced tier, draft): Terraform and Google Cloud Run. It covers state, reading a plan, separate environments, CI sign-in without keys, approvals, secrets, moving traffic in steps, going back, and backup and restore. Templates: a bootstrap and a service module with tests, a check that stops plans that delete, open or unprotect something, a deploy script that goes back by itself, and GitHub workflows that apply only the approved plan. They haven't been run against a real cloud project yet. The sources are listed in `references/sources.md`. All the text is original.

### Changed
- `sandhata-docker-build` 0.1.4, `sandhata-db-migrations` 0.1.1 and `sandhata-code-review` 0.3.6 point to it.

## [0.15.0] - 2026-12-30

### Added
- `sandhata-db-migrations` 0.1.0 (optional, advanced tier, draft): changing a live database without blocking it, losing data or breaking the release that's still running. Templates for Alembic and Postgres: short lock waits and one runner at a time, indexes and constraints added without blocking, a repeatable backfill, a CI check that finds edited or competing migrations and blocking statements, and tests that run each migration up, down and up again. The published skills consulted are listed with their licences in `references/sources.md`. All the text is original.

### Changed
- `sandhata-code-review` 0.3.5, `sandhata-access-control` 0.1.1 and `sandhata-python` 0.4.4 point to it.

## [0.14.0] - 2026-12-30

### Added
- `sandhata-access-control` 0.1.0 (optional, advanced tier, draft): tenancy, roles and permissions, sessions, tokens, API keys, staff access and row-level security. Templates: Postgres policies whose foreign keys carry the tenant, a database check for CI that fails when the service's login could get round the policies, and FastAPI access checks with tests for every route, role and a second tenant. The published skills consulted are listed with their licences in `references/sources.md`. All the text is original.

### Changed
- `sandhata-code-review` 0.3.4 and `sandhata-test-automation` 0.1.1 point to it.

## [0.13.0] - 2026-12-30

### Added
- `sandhata-test-automation` 0.1.0 (optional, adaptive tier, draft): which test belongs at which level, and how to run it safely, for browser, API, contract and load tests. It covers tenancy tests, a method for flaky tests, and load tests with agreed targets. Templates for Playwright, Schemathesis and k6 stay on a local address unless someone changes that on purpose. The published skills consulted are listed in `references/sources.md`. All the text is original.

### Changed
- `sandhata-python` 0.4.3 and `sandhata-typescript` 0.1.1 point to it for tests against the whole running system.

## [0.12.0] - 2026-12-30

### Added
- Review gate in the recommended hooks: an agent's `git push` is blocked until a separate reviewer has approved the exact code it contains. The reviewer records that with `python3 .sandhata/hooks/sandhata_hooks.py approve <files>`. Any later edit to an approved file cancels its approval; committing doesn't. The push has to be its own command, with the branch written out, so that the hook can tell what it sends. Documentation files need none. In Claude Code, the main agent and `sandhata-implementer` can't approve. See `docs/hooks.md`. **Repositories get it when they re-run `install.sh … --hooks` or `install_hooks.py`.** `SANDHATA_REVIEW_GATE=off` turns it off.

### Changed
- `sandhata-review-before-push` 0.2.0: the description now loads the skill for requests such as "change this and push" and "commit my work and push it". Before this, agents rarely loaded it and sometimes pushed unreviewed code. New step for recording the approval. Comment-only changes to code files are no longer exempt, and the user's own work is reviewed too when an agent pushes it.
- `sandhata-code-review` 0.3.3 and both `sandhata-reviewer` agents record the approval once no BLOCKER or MAJOR is left.

### Fixed
- The guard and the secret scan also see commands behind `cd other-repo &&`, `bash -c`, `timeout`, `if` and loops.
- `sandhata-delivery-planning` 0.1.1: the definition of done matches the new review rule.

## [0.11.0] - 2026-12-30

### Added
- `sandhata-typescript` 0.1.0 (optional, adaptive tier, draft): the Python standard's shared rules applied to TypeScript and JavaScript, for Node services, libraries, React and Next.js. Strict types, schemas at every boundary, cancellable requests with timeouts, no floating promises, server actions treated as public endpoints, 100% coverage, and npm settings that hold back new releases and install scripts. Templates for `package.json`, npm, tsconfig (TypeScript 7 next to 6), ESLint, Vitest, Prettier and a distroless Dockerfile. The published skills consulted are listed with their licences in `references/sources.md`. All the text is original.

### Changed
- `sandhata-docker-build` 0.1.3 points to the TypeScript Dockerfile.
- The implementer agents name the TypeScript skill, and the Go and Rust source notes say to keep it in step.

## [0.10.3] - 2026-12-29

### Fixed
- `sandhata-docker-build` 0.1.2: the description also covers failing builds, containers that won't run and quick questions. Before this, Claude Sonnet often answered those without loading the skill.

### Added
- `sandhata-docker-build`: a troubleshooting table in `references/dockerfile.md`, with fixes that keep the image hardened.

## [0.10.2] - 2026-12-29

### Fixed
- `sandhata-python` 0.4.2: the description gets a similar rewording to Go and Rust in 0.10.1, so that it also loads for debugging, flaky tests and quick questions. Before this, Claude Sonnet often answered those without loading the skill. It also points to `sandhata-code-review` for PR reviews and to `sandhata-docker-build` for image builds, and leaves other languages in a mixed repository alone.
- `sandhata-python` references: new advice on limiting concurrency, finding hangs, slow code and reproducing flaky tests.

## [0.10.1] - 2026-12-29

### Fixed
- `sandhata-go` 0.1.1 and `sandhata-rust` 0.1.1: the descriptions now also cover debugging, flaky tests and quick "what's the best way to…" questions, and apply when the user doesn't name the language. Before this, Claude Sonnet often answered those without loading the skill. They also point to `sandhata-code-review` for PR reviews, and leave other languages in a mixed repository alone.

## [0.10.0] - 2026-12-29

### Added
- `sandhata-go` 0.1.0 (optional, adaptive tier, draft): the Python standard's shared rules applied to Go, with modern Go idioms, errors handled once, `slog`, timeouts, goroutine ownership, the race detector, 100% coverage and `govulncheck`. Templates for golangci-lint, a Makefile and a distroless Dockerfile.
- `sandhata-rust` 0.1.0 (optional, adaptive tier, draft): the same shared rules applied to Rust, with types that rule out wrong states, `thiserror` and `anyhow`, `tracing`, redacted secrets, cancel-safe async, `unsafe` forbidden by default, 100% line coverage and `cargo deny`. Templates for `Cargo.toml` lints, clippy, cargo-deny, the toolchain, a Makefile and a distroless Dockerfile.
- Both draw on well-known published skills, listed with their licences in each `references/sources.md`. All the text is original.

### Changed
- `sandhata-docker-build` 0.1.1 points to the Go and Rust Dockerfiles.
- The implementer agents name all three language skills, and the README install example shows how to pick them.

## [0.9.0] - 2026-12-29

### Added
- `sandhata-docker-build` 0.1.0 (optional, adaptive tier, draft): hardened Dockerfile and a build pipeline that builds once, scans that exact file with Trivy, and pushes it only if it passes. Builds run after merge, once the full test suite has passed, and on a PR only when it changes the image inputs. The scan job has a read-only token, and the scanner is pinned by digest with no Docker socket or credentials, because Trivy's releases and action tags were hijacked in March 2026. Also covers SBOM and provenance attestations, expiring vulnerability exceptions, promotion by digest and a weekly rescan. Templates for Python and GitHub Actions, with an outline for Azure DevOps.
- `sandhata-ci-efficiency` 0.1.0 (mandatory, generic coding, adaptive tier, draft): what to run on each commit, PR and merge so that CI minutes are spent carefully, above all on private repositories. Relevant checks only, superseded runs cancelled, few jobs (each is billed as whole minutes), Docker builds and slow suites after merge, and required checks that never get stuck on pending. Includes a CI workflow template, a change-detection script that runs everything when unsure, and commands to measure billed minutes.
- `tests/test_scan_image.py` and `tests/test_changed_areas.py` for the two new scripts.

## [0.8.0] - 2026-12-15

### Added
- `sandhata-delivery-planning` 0.1.0 (mandatory, advanced tier, draft): turns a goal, design or gaps list into a living plan and, only when asked, GitHub issues. Combines the planning practices of Claude Code plan mode and the `feature-dev` plugin, Codex Plan mode and ExecPlans, Cursor Plan Mode, the Copilot Plan agent and widely used planning skills: no code before approval, explore before asking, defaults recorded as assumptions, decision-complete vertical slices with interfaces and observable acceptance criteria, review focus, and progress, decision and surprise logs. References for the issue template, definition of done, estimation, and branch and PR naming, plus a plan template (issue #2).
- `sandhata-solution-design` 0.1.0 (mandatory, advanced tier, draft): design docs and ADRs with real options against stated drivers, tenancy, a STRIDE threat model, privacy and residency, failure modes, rollout and rollback, evidence-based claims, critic and builder-check passes, and a hand-off to planning. References for the design doc and ADR templates (Nygard with MADR drivers and confirmation), a design review checklist mirroring the code-review hardening areas, and Mermaid diagrams that render on GitHub and Azure DevOps (issue #1).

### Changed
- `sandhata-planner` agents (Claude Code and Copilot) name both skills and return plans and designs as text instead of writing files.
- README catalogue and governance list the planning and design skills as mandatory; the model policy lists their tier.

## [0.7.0] - 2026-12-15

### Added
- `sandhata-promptfoo-evals` 0.1.0 (optional, advanced tier, draft): writing, running and reviewing promptfoo eval suites and red-team runs. Deterministic assertions first, calibrated model graders, synthetic data only, keys from the environment, sharing off (`PROMPTFOO_DISABLE_SHARING`, `sharing: false`, `--no-share`), telemetry and remote generation off, pinned promptfoo, CI release gates and a PR results summary. References for assertions, red-teaming, CI and release gates, and datasets, plus a starter suite with a grader calibration config. Based on promptfoo's agent-skill guidance (issue #3).

## [0.6.0] - 2026-12-15

### Changed
- Licensed under Apache-2.0 (was proprietary), with a `NOTICE` file. The repository is public.
- Skills and docs describe Sandhata's reference codebases generically, without internal product names or incident details: `sandhata-code-review` 0.3.2, `sandhata-python` 0.4.1.

## [0.5.0] - 2026-12-15

### Added
- Skill adoption levels (`metadata.adoption`), enforced by the validator:
  - Mandatory for everyone: planning (the `sandhata-planner` agent until the planning skill ships), generic coding (`sandhata-review-before-push`, `sandhata-secure-ai-usage`, `sandhata-concise`) and review (`sandhata-code-review`).
  - Optional: language-specific skills (`sandhata-python`).
- `install.sh --mandatory` installs only the mandatory set. Add `--skill` for your stack.
- `sandhata-concise` 0.1.0 (mandatory): answer first and keep chat short, with full prose for anything persisted and for safety. This is Sandhata's equivalent of Caveman.
- Per-tool concise settings: Claude `outputStyle: Concise` (`configs/claude/settings.concise.json`) and Codex `model_verbosity = "low"` in the Sandhata profiles.
- `docs/model-policy.md`: why Caveman is a pilot-only option, not mandatory.

### Changed
- README: the "v0.1 skeleton" status note is replaced by the mandatory and optional guidance, and the catalogue is split into those two groups.

## [0.4.0] - 2026-12-15

### Added
- Recommended agent hooks (`docs/hooks.md`). One standard-library script, `hooks/sandhata_hooks.py`, covers Claude Code, Codex, Cursor and Copilot:
  - Session start: Sandhata standards, git state, recent commits and personal session notes.
  - Before a tool runs: blocks broad recursive deletes, `git reset --hard`, force pushes, deleting protected branches, `--no-verify`, `git clean -x`/`-X`, staging secret files, reading secret files (including through `grep` and `sed`), and piping downloads into an interpreter. Parsing is quote- and heredoc-aware, so commit messages don't trigger it. Runs the secret scan (masked) before `git commit` and `git push`, and scans every tracked file on a first push.
  - After an edit: formats with ruff or the repo's prettier.
- Per-tool hook configs in `configs/hooks/`.
- `scripts/install_hooks.py`: merges the hooks into existing tool configs without losing your entries, upgrades when re-run, and changes nothing if an existing config is invalid.
- `install.sh --hooks` (project scope).
- `tests/test_hooks.py`.

## [0.3.0] - 2026-12-15

### Added
- `docs/model-policy.md`: advanced, standard and light model tiers for planning, design, review and coding. Covers how each tool applies them (Claude Code, Copilot, Codex, Cursor, web apps), the subagent review-before-push loop, and token budgets as recommendations rather than hard caps.
- `sandhata-review-before-push` 0.1.0 (draft): before an agent pushes code it wrote, a reviewer subagent on a different, preferably advanced, model reviews the diff. The author fixes every BLOCKER and MAJOR, repeats for up to 3 rounds, and records the review in the PR.
- Model-pinning agents:
  - `agents/` for Claude Code: `sandhata-reviewer` and `sandhata-planner` on Opus, `sandhata-implementer` on Sonnet.
  - `configs/copilot/agents/`: the same three agents for Copilot.
  - `configs/codex/`: `sandhata-advanced` and `sandhata-standard` profiles.
- `install.sh` installs the agents:
  - Claude: `.claude/agents`.
  - Copilot: `.github/agents` (project) or `~/.copilot/agents` (user), always as copies so you can set `model:`.
  - A re-run upgrades agents you haven't touched, keeps your customised `model:` line, and keeps files with other local edits unless you pass `--force`. Install hashes are recorded in `.sandhata-agents.sha256`. `--no-agents` skips the agents.
- Step-by-step usage guides for Codex, Cursor and GitHub Copilot / VS Code (`docs/tools/`): installing, checking the skills loaded, calling a skill explicitly, choosing the model tier, worked examples and troubleshooting. Also a quick-reference table in the README.
- `tests/test_validate_skills.py`: tests for the validator's model-tier, `model` and `effort` rules.

### Changed
- Every skill declares `metadata.model-tier`.
- The validator enforces the tier, checks `model` (an alias or a `claude-…` ID) and `effort`, and requires advanced-tier skills to set `model` (opus or fable), `effort` (high or above) and a `## Model` section.
- `sandhata-code-review` 0.3.1:
  - Advanced tier (`model: opus`, `effort: high`).
  - Hands the review to `sandhata-reviewer` when it isn't on an advanced model, or marks the review preliminary.
  - Recommends splitting PRs over about 400 changed lines.
  - Reports findings back to the calling agent during a pre-push review.
- `sandhata-python` 0.4.0: adaptive tier, with rules for when to escalate. The independent pre-push review is now part of the workflow and the definition of done.
- `sandhata-secure-ai-usage` 0.1.1: adaptive tier.
- Agents: `sandhata-implementer` must run the pre-push review loop, and `sandhata-reviewer` reports back to the calling agent.

### Fixed
- `install.sh` exits non-zero on an invalid `--tool`.
- `--help` no longer prints script code.
- `--scope custom` says the agents were skipped.

## [0.2.0] - 2026-12-15

### Changed
- `sandhata-code-review` 0.2.0: every review is adversarial. It posts one short verdict summary (approved or changes requested, and why) and puts every finding inline. Coverage below 100% is a blocker, and so are hard-coded secrets and committed `.env` or key files. Added references: an adversarial method, a hardening checklist taken from an internal product hardening backlog, posting to GitHub and other platforms, and sources. Added scripts: `check_pr_hygiene.py` (secrets and forbidden files in added lines) and `coverage_gate.py` (total and changed-line coverage from coverage.py JSON or LCOV).
- `sandhata-python` 0.2.0: the unit test coverage standard is now 100%.
- CI runs the script tests and scans this repo for secrets and env files.

### Added
- `tests/test_review_scripts.py`: tests for both review scripts.

## [0.1.0] - 2026-12-15

### Added
- Repository skeleton: README, contributing guide, governance and authoring guide.
- Setup guides for Claude, OpenAI Codex / ChatGPT, Cursor and GitHub Copilot.
- `scripts/install.sh`, `scripts/validate_skills.py`, `scripts/package_skills.sh`.
- Claude Code plugin and marketplace manifests.
- CI workflow that validates every skill on each PR.
- `sandhata-python` (draft): the Sandhata Python standard, based on Sandhata's reference codebases plus community practice, with references for project setup, testing, errors/logging/config and security/dependencies, and starter `pyproject.toml` / `ruff.toml` templates.
- Starter skills (draft): `sandhata-code-review`, `sandhata-secure-ai-usage`.
- Skill template under `templates/skill-template`.
