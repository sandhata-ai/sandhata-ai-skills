---
name: sandhata-ci-efficiency
description: >-
  Design or trim CI pipelines so they spend as few runner minutes as possible
  without losing a safety check, especially on private repositories where
  minutes are billed: run only the checks a change needs, cancel superseded
  runs, avoid duplicate runs, and move Docker builds and other slow work to
  after merge. Use when the user asks to create or change a CI workflow, reduce
  CI time, cost or Actions minutes, speed up a slow pipeline, add path filters,
  caching or concurrency, decide what runs on a commit, PR or merge, or fix a
  required check stuck on pending. Not for the content of an image build or
  scan (use sandhata-docker-build).
metadata:
  owner: ai-practice
  version: 0.1.0
  status: draft
  model-tier: adaptive
  adoption: mandatory
---

# CI efficiency

**The rule:** each check runs at the cheapest point where it can still stop the problem, and only when the change could affect it. When in doubt about whether a change is relevant, run the check.

GitHub Actions is the worked example. The principles apply to any CI system.

## Model
Routine workflow edits are standard-tier. Use an advanced model when changing required checks, workflow permissions, secrets or anything that decides whether a safety check runs.

## What runs when

| Point | Run | Don't run |
|---|---|---|
| **Local, before commit** (hooks, free) | Format, lint, secret scan, fast tests | |
| **Commit on a branch with no PR** | Nothing | Any workflow: no `push` trigger for feature branches |
| **Draft PR** | Secret scan only, then stop with a red check so an untested draft never looks ready | Everything else: it starts when the PR is marked ready |
| **PR commit** | Secret scan always. Lint, tests, static analysis and dependency audit for the areas that changed | Docker builds, end-to-end suites, deploys, the full matrix |
| **PR that changes the Dockerfile, lockfile or pipeline** | The above, plus the image build and scan | Publishing |
| **After merge to `main`** | The full test suite once, then the image build, scan, publish and deploy | Checks for documentation-only merges |
| **Nightly or weekly** | Long end-to-end tests, wide matrix, full dependency audit, image rescan | Nightly runs on a repo nobody is changing: weekly is enough |

Work moved to after merge still has to **block the release**. Make the image build a job that `needs` the full suite, in the same workflow run: two workflows that both start on the merge don't wait for each other. If it fails, nothing is published or deployed, and the author fixes forward or reverts straight away. Don't defer a check if a failure on `main` would hurt before anyone sees it, for example a database migration test.

## Never cut to save minutes
- The secret scan on every PR, whatever changed.
- The tests and 100% coverage gate for code that changed, and the full suite before a release.
- The image scan before a publish.
- Static analysis (SAST) on changed code, and dependency audits when a lockfile changes and weekly.
- `permissions` limits and version pins.

If the budget can't cover these, tell the user. Don't drop them quietly.

## Workflow

### 1. Measure first
Find where the minutes go before changing anything. Read `references/measuring.md` for the commands. Check whether the repository is public: standard GitHub runners are free there, so optimise for waiting time instead of minutes.

### 2. Apply the savings, largest first
1. **Remove duplicate runs.** `on: [push, pull_request]` runs everything twice for each PR commit. Use `pull_request`, plus `push` on `main` only.
2. **Cancel superseded runs** on PRs with `concurrency` and `cancel-in-progress`. Never cancel a running publish, deploy or migration.
3. **Defer the slow work** to after merge, as in the table above.
4. **Run only the relevant areas,** using `assets/changed-areas.sh`.
5. **Merge small jobs.** GitHub rounds **each job** up to a whole minute, so five 10-second jobs cost five minutes and one job with five steps costs one. Split a job only for different permissions, a different OS, or a real gain in waiting time on a long suite.
6. **Cache dependencies,** keyed on the lockfile. Check that the restore is faster than the install.
7. **Use the cheapest runner that works.** Linux by default; macOS costs about ten times as much. Use Windows and macOS only for code that ships there, and preferably after merge or nightly.
8. **Set `timeout-minutes` on every job,** at about twice its normal time. The default is six hours, so one hung job can use a large part of a month's allowance.
9. **Trim matrices.** Test the oldest and newest supported version on PRs, and the full matrix nightly.
10. **Group bot updates** into one weekly PR.

### 3. Keep required checks working
This is where path filters go wrong:

| How the check is skipped | What GitHub reports | Effect on a required check |
|---|---|---|
| Workflow-level `paths`, `branches` or `[skip ci]` | Pending | **Blocks the merge for ever** |
| Job or step `if:` | Success | Passes |

So a required workflow always starts, and decides **inside** the job which steps to run. Use workflow-level `paths` only for workflows that aren't required, such as the image build.

With a **merge queue**, the required workflow also needs the `merge_group` trigger, or the queue waits for a check that never starts.

One more trap: a job skipped because the job it `needs` **failed** also counts as passed. If you require a job that depends on others, give it `if: ${{ always() }}` and make it fail unless every needed job's result is `success` or an intended `skipped`.

### 4. Use the template
Copy `assets/ci.yml` to `.github/workflows/` and `assets/changed-areas.sh` to `scripts/`, then adapt every line marked `ADAPT`. Its `CI` job is safe to require. A second job calls the image build after a merge, once `CI` has passed; remove it if the repo ships no image. Look up the current action releases and pin them by commit SHA. The image workflow comes from `sandhata-docker-build`.

`changed-areas.sh` fails safe: a file it doesn't recognise, or a comparison it can't make, runs **everything**, and the workflow fails if the script gives no answer. Keep it that way. Prefer it to a third-party "changed files" action, which adds a supply-chain risk for a few lines of shell.

### 5. Prove it
Open a test PR for each case and record which steps ran: documentation only, one area, a file no rule matches, and two quick pushes (the first run is cancelled). Then compare the minutes with step 1.

## Output contract
```
Repo: private, Linux runners
Before: 14 billed minutes per PR commit (6 jobs, Docker build on every commit)
After:  4 per PR commit, 1 for docs only, 11 once per merge (measured on 3 runs)
Moved after merge: Docker build and scan, end-to-end tests. Both still block the publish
Unchanged: secret scan, unit tests, coverage gate
Required check: "CI" only. Admin to remove "docker" from the required list
```
Mark a figure as an estimate if you didn't measure it. Changing required checks, billing budgets or other repository settings is for an admin: propose it, don't do it unless asked.

## Common mistakes
- Requiring a check from a path-filtered workflow. Every other PR is blocked.
- A path list that misses a shared folder, so a breaking change skips its tests. Unknown files must run everything.
- `continue-on-error`, or skipping a test because it's slow. That hides the failure and still costs the minutes.
- Re-running a flaky job until it passes. Fix the test: every retry is paid for.
- `pull_request_target` as a shortcut for secrets. It can run untrusted code with write access.
- Self-hosted runners as a quick saving. They need patching and isolation, and must never serve a public repository.

## References
- `references/measuring.md`: when finding where the minutes go, estimating cost, or reporting a before and after
- `references/other-ci.md`: when the pipeline is on Azure DevOps or GitLab
- `assets/ci.yml`, `assets/changed-areas.sh`: the starter workflow and its change detection
