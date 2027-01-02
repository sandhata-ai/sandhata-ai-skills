---
name: sandhata-code-review
description: >-
  Adversarial code review to the Sandhata standard for a pull request, branch,
  diff or staged changes. Posts one short verdict comment (approved or changes
  requested, and why) followed by inline comments on the exact lines. Enforces
  100% unit test coverage, no hard-coded secrets or API keys, no committed .env
  or key files, and the Sandhata hardening checklist (auth, tenancy, input
  validation, errors, logging, timeouts, containers, AI guardrails). Use when the
  user asks to review code, a PR, an MR or a diff, check changes before merging,
  or asks "is this ready to merge?". Not for writing new features.
model: opus
effort: high
metadata:
  owner: ai-practice
  version: 0.5.2
  status: draft
  model-tier: advanced
  adoption: mandatory
---

# Sandhata code review

## Non-negotiables

1. **Every review is adversarial.** Assume the change is wrong, insecure or fragile until the code proves otherwise. Review as an attacker, a hostile tenant, a failing provider and a production incident would. Don't accept "it works on the happy path." Details are in `references/adversarial-method.md`.
2. **Every finding is evidence-based.** Being adversarial doesn't mean inventing problems. Each finding names a file and line, a concrete failure or attack scenario, and a fix. A suspicion you can't back up gets dropped, or becomes a clearly labelled question.
3. **Comments are always inline**, on the exact line or lines they concern. The one exception is a **single short summary comment at the top**, posted first, that states the verdict and why. Findings never live only in the summary.
4. **Unit test coverage must be 100%.** Anything below 100% is flagged, both on the changed lines and for the package total. Uncovered changed lines get inline comments.
5. **No hard-coded secrets.** API keys, tokens, passwords, private keys and connection strings with credentials in any added line (code, config, prompts, scripts, docs, tests) are a **BLOCKER**.
6. **No committed secret files.** `.env` and `.env.*` (except `.env.example`, `.env.sample` and `.env.template` that hold placeholders only), key and certificate files, service-account JSON, `*.tfstate` and similar are a **BLOCKER**. The one exception: env files without secrets that the repository lists in `.sandhata/allowed-env-files`. Check their values, and that a new entry in the list is justified.
7. **Reviews run on an advanced model** (Claude Opus or Fable, or the organisation's most capable OpenAI model) at high effort. See "Model" below.

## Model

This skill's tier is **advanced** (`docs/model-policy.md` in the skills repo).
Settle who reviews **before you open the diff**, also when it's small:
1. **You run on an advanced model:** review it yourself.
2. **You run on a lower tier, and were told that no advanced model is available** (its quota is used up, or the plan has none): you are the fallback. Review it yourself, at high effort.
3. **You run on a lower tier, and weren't told that:** hand the whole review to the `sandhata-reviewer` agent, or another agent on an advanced model, and relay its result.
   - **It fails because the quota is used up or the plan has none:** don't wait. Try the other advanced model first, if you have it (Opus or Fable). If none is left, start the reviewer again on the next tier down, and tell it the reason. If you can't, you are the fallback.
   - **Your tool can't start an agent on another model:** ask the user to start the review on an advanced model. If they say that none is available, you are the fallback. If you can't ask, or they want your review anyway, it's preliminary.

A fallback review is a full review, and **it may approve**, whatever the change touches. Any other review on a lower tier is **preliminary**: it never approves. Cost and speed don't make it a fallback.

**Never approve a change that you wrote, not even as the fallback.** A fresh session or subagent has to review it (`sandhata-review-before-push`). If there is none, report your findings as a self-check, without a verdict.

**Name the model that ran the review**, in the last line of the summary (step 6). For a fallback, add the reason. If you can't tell which model you are, write `unknown model`, and treat it as a lower tier. In Claude Code, `/sandhata-code-review` normally switches that turn to Opus, whatever the session runs on.

**Size check:** if the PR changes more than about **400 lines** (excluding lockfiles and generated files), say so in the summary and recommend splitting it. Review it anyway, but list which areas got the deepest attention.

## Steps

### 1. Establish scope and intent
- **First settle who reviews** (see "Model"), before you open the diff.
- Work out exactly what is under review: the PR (`gh pr view <n> --json title,body,baseRefName,headRefName,files`), the branch compared with its base, or the staged diff. Review the changed lines **and** the code they affect (callers, routes, config, migrations).
- Read the PR description and the linked issue. Check that the change does what the issue asked, and nothing it shouldn't.
- Read the repo's own rules (`AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, definition of done). Where they're stricter than this skill, they apply too.
- **Open `references/hardening-checklist.md` together with the diff, in every review, also for a one-line change.** It holds Sandhata's own rules, and a review from general knowledge misses them. You need it in step 3. If you can't open it, the review is preliminary (step 5).

**Read every changed line, but don't print the same thing twice without a reason.** Verifying a finding and the last look before you approve are good reasons. Everything you print stays in your context and is paid for again with every later step:
- Start with the list of changed files and their sizes (`git diff --stat`). Leave lockfiles out of the diff that you read, and check them separately. Read a small diff in one go, and one of more than about 400 lines file by file. If the tool cuts the output off, read the rest in parts.
- **Lockfile:** check every added or changed entry with a script: does the manifest or another package need it, does its URL use https and the usual registry, do version, URL and hash belong together, does it run an install script? Without web access, check the rest, and report that nobody has compared the hashes with the registry. Read the entries yourself only if you can't parse the file.
- **Generated file:** generate it again in a temporary copy outside the repository, and compare. **Vendored code:** compare it with the upstream release of that version. If you can't do exactly that, for example because the generator is missing or you have no web access, **read every changed line of the file**, in parts if it's long. A script of your own that looks for unusual lines doesn't replace that. If there are too many changed lines to read, or it's a binary that you can't open, that's a MAJOR finding, because nobody knows what the change contains. The fix is the generator, the upstream source or a smaller file. For a removed file, check that nothing uses it any more instead of reading it.
- Name in your report what you checked by command, and anything that you neither checked nor read.
- Write the output of tests, builds and scans to a temporary file outside the repository. Show the exit code of the command itself (not of a `tail` after it), failures, skipped tests and the summary. Open the file where that isn't enough.
- Run independent checks in one call.

### 2. Run the mechanical gates first
Run these from the repository root. The script paths are relative to this skill's folder.

```bash
# Secrets and forbidden files in what the change adds
python3 scripts/check_pr_hygiene.py --base origin/<base-branch>      # or --staged for local changes

# Unit tests with coverage, using the repo's own command, producing coverage.json or lcov.info, e.g.
uv run pytest --cov=<pkg> --cov-report=json
python3 scripts/coverage_gate.py --report coverage.json --base origin/<base-branch>
```

- Both scripts exit non-zero when they find something and print `path:line` locations. Every location becomes an inline comment.
- If the tests fail, that's a BLOCKER. Report the failing test names.
- If you can't run coverage (no test setup, or no tool access), **say so in the summary and flag it**. Never assume coverage is fine.
- Also check CI status (`gh pr checks <n>`). A red required check is a BLOCKER.
- **The API contract.** Does the change alter what a client of an HTTP API sees: a path, method, parameter, body, answer, status code or sign-in? A fix inside a handler doesn't. Then exactly one of these applies:
  - The service has an OpenAPI file (`openapi.json` or similar), and it isn't updated: MAJOR. Generate it if you can: no difference means no finding.
  - The PR creates a new API service without such a file: MAJOR.
  - The service was there before, and has no such file: one MINOR on the endpoint's line that suggests a follow-up task. It doesn't hold up the PR.

### 3. Adversarial pass
If you haven't opened `references/hardening-checklist.md` yet, open it now. Find every kind of change in the diff in this table. A file can match several rows. Check it against **every item** in those sections of the checklist, then ask how you would break this change, and try to. The last column is only a reminder of what small changes often miss, not the full list. The table is the minimum: also check any other section the change could touch.

| The diff touches | Checklist sections | Often missed |
|---|---|---|
| Any file | 1, 11, 12 | A secret in a test or doc. README not updated for new behaviour, endpoints or settings |
| A setting or environment variable | 1 | Missing from `.env.example` or from one environment's deploy config. A fallback for a required secret |
| A route, webhook, socket or sign-in | 2, 3, 4, 5, 6, 7 | No test that another tenant is refused. No rate limit on sign-in. A list without a maximum |
| Any other code: service, library, job or script | 2, 3, 4, 5, 6, 7 | A tenant filter dropped from a query. Personal data in a log line. No timeout on an outbound call |
| A new service | All (8 only if it uses AI) | No health endpoint |
| A web page or front-end | 1, 4, 5, 6 | A secret in a variable the browser can read |
| A prompt, AI model, tool (definition or code) or guardrail | 1, 6, 8 | No eval results (in the PR, or given to you before a push), even for one changed sentence |
| A Dockerfile, dependency, lockfile or CI workflow | 1, 9 | Base image not pinned by digest |
| A migration, stored model, Terraform or deploy file | 1, 10 | No `lock_timeout`, neither in the migration nor in `env.py`. Code of the previous release that breaks |

### 4. Verify every finding
For each candidate finding, re-read the code around it (callers, guards, config). Confirm that the scenario is reachable, and write it down. Drop anything you can't back up. Mark pre-existing problems that the change didn't introduce as `[PRE-EXISTING]`. They don't block, unless the change makes them worse.

### 5. Decide the verdict
- **CHANGES REQUESTED** if there's any BLOCKER or MAJOR finding. That includes coverage below 100%, a secret, a forbidden file, failing tests or red CI.
- **APPROVED** only when there are no BLOCKER or MAJOR findings. MINOR and NIT findings can still be posted inline with an approval.
- **PRELIMINARY, not approved** when nothing blocks, but you couldn't open the hardening checklist, or you're on a lower tier and aren't the fallback (see "Model"). Say so in the summary, and don't record an approval.

### 6. Post the review
Post **one** review. Its body is the short summary, and every finding is an inline comment. The exact `gh` commands and JSON are in `references/posting-to-github.md`.

**Summary comment** (the review body, 2 to 4 lines plus the model that ran the review, nothing else):

```
❌ Changes requested: hard-coded Stripe key in deploy/config.py, 3 uncovered changed lines
(coverage 96.4% on changed lines, 81.2% total; standard is 100%), and an unauthenticated webhook.
4 blockers, 2 majors, 1 minor. See inline comments.
Reviewed by: Claude Opus
```
```
✅ Approved: tenant scoping, error handling and tests are sound; coverage 100% (changed and total);
no secrets or env files. 2 minor suggestions inline.
Reviewed by: Claude Sonnet (fallback: Opus quota used up)
```

**Inline comment format** (one per finding, on the exact line):

```
**[BLOCKER] Hard-coded secret**
A live payment-provider API key is committed here and also sent to the LLM inside the prompt.
Scenario: anyone with repo read access, or any caller who talks the agent into repeating its prompt, gets the key.
Fix: remove it, rotate the key, and inject it server-side from the secret manager at tool-call time.
```

Severity levels:
- **BLOCKER**: security hole, secret or key file, data leak, cross-tenant access, data loss, wrong behaviour, failing tests or CI, coverage below 100%.
- **MAJOR**: likely bug, missing timeout or error handling, a reliability risk under load, a missing test for a behaviour, missing docs or config entries, changes in a generated or vendored file (not a lockfile) that were neither compared with the source nor all read (step 1).
- **MINOR**: maintainability issue worth fixing now.
- **NIT**: optional polish. Prefix it with `Nit:`.

**Reviewing for another agent before it pushes** (`sandhata-review-before-push`): don't post. Return the verdict line, the model line and the findings (`path:line [SEVERITY] title / scenario / fix`) to the agent that asked. On re-review, mark each earlier finding as resolved or still open. If another reviewer found them, check them in the code yourself: don't take the author's word that they are fixed. If the repo or your home folder has `.sandhata/hooks/sandhata_hooks.py`, record your approval once you have checked the change against the hardening checklist and no BLOCKER or MAJOR is left: run `python3 .sandhata/hooks/sandhata_hooks.py approve <the files you reviewed>` (with `~/` in front if it's only in the home folder). The push is blocked until you do.

If you're not on GitHub, or can't post: produce the same structure in your reply. Put the summary first, then each finding as `path:line` followed by the inline comment text, ordered by severity.

## Rules
- Review **every changed line**, not a sample. Read the whole file when a change depends on context.
- Don't restate what the code does. Post only problems, risks and real questions.
- One finding per comment. Merge duplicates, and point to the first instance from the others ("same as `auth.py:42`").
- Respect the repo's tooling decisions (formatter, linter). Don't flag what the formatter owns.
- Never approve on trust. "Tests pass" isn't evidence that the tests cover the change.
- Never print a secret's value in a comment. Name its type and location only, masked (`sk_live_…9f2c`).
- If a secret has already been pushed, the fix includes **rotating** it. Deleting the line isn't enough.

## References: read when needed, except the checklist
- `references/adversarial-method.md`: how to run the adversarial pass, attacker personas, and rationalisations to reject
- `references/hardening-checklist.md`: **read in every review**. What to check, area by area, taken from the Sandhata hardening backlog
- `references/posting-to-github.md`: posting the summary and inline comments with `gh`, and other platforms
- `references/sources.md`: where these rules come from
- `scripts/check_pr_hygiene.py`: secret and forbidden-file scanner for added lines
- `scripts/coverage_gate.py`: total coverage and uncovered changed lines, from coverage.py JSON or LCOV
