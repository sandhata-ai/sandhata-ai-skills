# CI and release gates

## When evals run

| Trigger | What runs | Why |
|---|---|---|
| PR with the `run-evals` label, or PRs touching prompts, tool definitions, model settings or guardrails | The affected suites | They cost money, so don't run them on every push |
| Merge to the release branch | All regression suites | **Release gate**: a red suite blocks the release |
| Nightly or weekly schedule | Regression suites plus red-teaming | Catches provider and model drift |

## A GitHub Actions job

```yaml
evals:
  # Same-repo PRs only: fork PRs get no secrets. Never switch to pull_request_target to get them.
  if: >-
    contains(github.event.pull_request.labels.*.name, 'run-evals') &&
    github.event.pull_request.head.repo.full_name == github.repository
  runs-on: ubuntu-latest
  timeout-minutes: 30
  env:
    PROMPTFOO_VERSION: "x.y.z"              # the repo's pinned version
    PROMPTFOO_DISABLE_TELEMETRY: "1"
    PROMPTFOO_DISABLE_UPDATE: "1"
    PROMPTFOO_DISABLE_SHARING: "true"
    OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
  steps:
    - uses: actions/checkout@<pinned-sha>
    - uses: actions/setup-node@<pinned-sha>
      with: { node-version: 22 }
    - name: Run evals
      run: |
        mkdir -p results
        configs=$(git ls-files 'evals/**/promptfooconfig.yaml' | grep -v '/_template/' || true)
        [ -n "$configs" ] || { echo "No eval suites found"; exit 1; }
        status=0
        for cfg in $configs; do
          out="results/$(dirname "$cfg" | tr / _).json"
          npx --yes "promptfoo@${PROMPTFOO_VERSION}" eval -c "$cfg" --no-share --no-cache -o "$out" || status=$?
          # Fail if the suite ran no real tests. A tests glob that matches nothing still runs one
          # implicit test with no description, so count only described tests.
          jq -e '[.results.results[] | select(.testCase.description != null)] | length > 0' "$out" >/dev/null \
            || { echo "No tests ran for $cfg"; status=1; }
        done
        exit "$status"
    - uses: actions/upload-artifact@<pinned-sha>
      if: always()
      with: { name: eval-results, path: results/, retention-days: 30 }
```

- **The gate is the exit code.** `promptfoo eval` exits `100` if any test fails, or if the pass rate is below `PROMPTFOO_PASS_RATE_THRESHOLD` (default 100%). It exits `1` on other errors. Keep the default of 100% for regression suites. Set a lower threshold only for a documented exploratory suite.
- **Pin everything:** the promptfoo version, the Actions by commit SHA, and the provider and grader model versions.
- **Secrets** come from the CI secret store. They are never in YAML, and never echoed.
- **Fork PRs** don't get secrets. The job's `if` runs evals only for branches in the repository.
- **No caching in gate runs.** Gate, release and scheduled runs use `--no-cache`, so they measure today's model rather than replaying yesterday's responses (and `latency` assertions error on cached results).
- **Zero tests is a failure.** The job fails if no suites are found or a suite runs no tests. Every test must have a `description` for this check to count it, and `defaultTest` must not set one. Check the `jq` path against a real `results.json` from your pinned version.
- Upload `results/` as an artifact with a short retention. Don't publish them, because outputs can contain sensitive text. For sensitive suites, set `PROMPTFOO_STRIP_RESPONSE_OUTPUT=true` and `PROMPTFOO_STRIP_TEST_VARS=true` in the eval step's `env`: they apply when results are written, not afterwards. The trade-off is that stripped results can't be read for debugging, so debug locally on synthetic data.

## Cost control

- Deterministic assertions cost nothing beyond the target call. Each model-graded assertion adds a grader call.
- Run suites only when they're needed (the `run-evals` label and path filters), rather than caching responses, which would hide drift.
- While iterating locally, re-run only the failures with `--filter-failing results.json`.
- Use a smaller grader model where calibration shows it agrees with a larger one.
- Bound the run: `timeout-minutes`, `--max-concurrency` for rate limits, and `numTests` for red-teaming.
- Add a `cost` assertion to cap per-test spend, and record the total cost in the PR summary.
- Track spend per suite. If a suite costs more than its value, cut duplicated or rubric-only cases first.

## Release gate

A release that changes prompts, tools, models or guardrails needs:
1. Every regression suite green on the release commit, with the pinned promptfoo and models.
2. A red-team run within the release window, with no unresolved high-risk findings, or with each accepted finding signed off and owned.
3. The results summary linked in the release notes.

## Storing results

- Keep `results.json` from the release run with the release record (an artifact or a private bucket) for audit, with retention set by the project's data policy.
- Don't commit results with model outputs to the repo. Commit only the suite (config, prompts, tests and fixtures).
