---
name: sandhata-promptfoo-evals
description: >-
  Write, run, extend and review promptfoo eval suites and red-team runs for
  LLM prompts, tools and agents, the Sandhata way: deterministic assertions
  first, calibrated model-graded checks, synthetic data only, keys from the
  environment, pinned promptfoo, results in the PR. Use when the user asks for
  an eval, eval suite, promptfoo config or LLM test cases; to compare models or
  prompts; to red-team an agent or test guardrails and prompt-injection
  resistance; or when a change touches prompts, tool definitions, models or
  guardrails. Not for ordinary unit tests.
model: opus
effort: high
metadata:
  owner: ai-practice
  version: 0.1.0
  status: draft
  model-tier: advanced
  adoption: optional
---

# promptfoo evals and red-teaming

Unit tests can't see what a prompt, tool definition, model or guardrail change does to an agent's behaviour. Evals can. Every such change ships with an eval suite that runs green, and its results go in the PR (`sandhata-code-review` asks for them).

Built on promptfoo's own agent-skill guidance ([docs](https://www.promptfoo.dev/docs/integrations/agent-skill/), MIT) plus Sandhata rules for data, secrets and CI. All text here is original.

## Model
**Designing** a suite (choosing behaviours, assertions, rubrics, red-team scope) is advanced-tier work: run it on Opus or Fable (`sandhata-planner` or this skill by name). **Running** an existing suite and reading its results is standard-tier work. On a lower tier, say so and keep the design to deterministic assertions until an advanced model reviews it.

## Non-negotiables
1. **Synthetic data only.** No real caller, customer, client or personal data in prompts, vars, fixtures or recorded outputs. See `references/datasets.md`.
2. **Keys come from the environment.** In YAML use `'{{env.OPENAI_API_KEY}}'`, never a literal key, never shell-style `$VAR`, and never a secret under a provider's `config.env` (it can appear in exported results). The secret scan blocks literals.
3. **Nothing leaves the approved boundary.** Set `PROMPTFOO_DISABLE_SHARING=true` and `PROMPTFOO_DISABLE_TELEMETRY=1` in the environment, and `sharing: false` in every config. promptfoo otherwise auto-shares when you're logged in to its cloud, and `redteam run` has no `--no-share` flag. Pass `--no-share` to `eval` as well. For red-teaming, set `PROMPTFOO_DISABLE_REMOTE_GENERATION=true` unless the data is approved for promptfoo's hosted API (some plugins then can't run: see `references/red-teaming.md`). Target and grader calls go to their own providers, so only send data approved for them.
4. **Pin promptfoo.** Use one exact version per repo (`npx promptfoo@<x.y.z>` or a lockfile devDependency), the same locally and in CI. Upgrade it in its own PR.
5. **Deterministic assertions first.** Use a model grader only for what code can't check, and calibrate it before trusting it.
6. **Suites are code.** They go through `sandhata-review-before-push` and the normal PR review like any other change.

## Workflow

### 1. Find or scaffold the suite
- Use the repo's eval layout if it has one. Otherwise: `evals/<app>/<suite>/` with `promptfooconfig.yaml`, `prompts/` and `tests/`. Copy `assets/_template/` for a new suite.
- Start every config with the schema comment: `# yaml-language-server: $schema=https://promptfoo.dev/config-schema.json`.

### 2. Write down the behaviours that matter
Before any YAML, list what must be true: the right tool is called with the right arguments, the output follows the JSON contract, it refuses out-of-scope requests, it doesn't leak the system prompt, it states only facts from the source. Each behaviour becomes one or more test cases.

### 3. Link the real prompts and code
- Point at the prompt the app actually uses (`file://../../app/prompts/main.txt`), so the eval tracks the code. Don't paste a copy.
- If the app builds prompts or calls tools in code, use a Python or JavaScript provider (`file://provider.py`) that calls the real code path.
- Providers: one for a regression suite, two when comparing models. Set `temperature: 0`. Record model versions in the config.

### 4. Write the tests
- Each test gets a short, specific `description`, its `vars`, and `assert`.
- Cover the happy path, edge cases, every known regression (one test per fixed bug), safety and refusal cases, and output-format compliance.
- Put shared assertions in `defaultTest`. `assertionTemplates` with `$ref: '#/assertionTemplates/<name>'` works only for tests written inline in `promptfooconfig.yaml`; tests in separate files resolve `$ref` against their own file, so use `defaultTest` or a file path (`$ref: '../assertions.yaml#/refusal'`).
- For more than about 20 cases, load from files (`tests: file://tests/*.yaml` or a CSV).

### 5. Choose assertions
Follow the order in `references/assertions.md`:
1. Exact checks: `equals`, `contains`, `icontains`, `regex`, `starts-with`, and `not-` variants.
2. Structure: `is-json` with a schema, `contains-json`, plus a `javascript` or `python` assertion on the parsed value. A JSON check alone passes wrong answers.
3. Tool calls: assert on the tool name and arguments, not on prose.
4. Budgets: `latency`, `cost`.
5. Only then, model-graded checks: `llm-rubric`, `factuality`, `context-faithfulness`.
   - Set the grader explicitly in `defaultTest.options.provider`.
   - Inline the source text in the rubric with `{{var}}`.
   - Check that a known-good output passes and deliberately wrong ones fail before trusting the scores.

### 6. Validate and run
```bash
npx promptfoo@<x.y.z> validate config -c evals/<app>/<suite>/promptfooconfig.yaml
npx promptfoo@<x.y.z> eval -c evals/<app>/<suite>/promptfooconfig.yaml \
  --no-share --no-cache -o evals/<app>/<suite>/results.json
```
- Always use `--no-cache` for runs whose result you report or gate on: cached responses hide model drift, and `latency` assertions error on cached results. A cache is only for quick local iteration; `--filter-failing results.json` re-runs just the failures.
- `eval` exits `100` when any test fails, or when the pass rate is below `PROMPTFOO_PASS_RATE_THRESHOLD`, and `1` on other errors.
- Read `success`, `score` and `error` per result in the JSON. Keep grader or transport errors apart from assertion failures: an error isn't a pass.
- For a suspected flaky case, use `--repeat 5`. Fix the flakiness (a tighter assertion, a lower temperature) rather than lowering the bar.
- Don't open `promptfoo view` unless the user asks.

### 7. Iterate, then report
Fix the prompt or code, not the assertion, unless the assertion was wrong. Then give the summary below for the PR.

## Output contract (paste into the PR)
```
Eval: evals/<app>/<suite> (promptfoo <x.y.z>, provider <model>, grader <model>)
Result: 42/42 passed (deterministic 35, model-graded 7), 0 errors, cost $0.18
Changed: prompts/main.txt (tightened refusal), tests/refusals.yaml (+3 regression cases)
Run: npx promptfoo@<x.y.z> eval -c evals/<app>/<suite>/promptfooconfig.yaml --no-share
Env: OPENAI_API_KEY (from the environment or CI secret)
TODO: grader calibration for the tone rubric is pending
```

## Red-teaming
For guardrails, prompt injection, jailbreaks, data leakage and tool misuse, follow `references/red-teaming.md`. Red-team configs use `targets` and `redteam:` instead of `tests:`. They run against a test account and test tenant, never production identities.

## Common mistakes
- A rubric that says "the article" without inlining it: the grader can't see it.
- `options.transform` stripping markdown fences or whitespace the real app doesn't strip, which hides a contract failure.
- Only `is-json`, with no check of the values.
- A model grader where `equals`, `is-json` or `javascript` would do. It's slower, costs money and is flaky.
- `--share` or default cloud sharing with client data.
- Lowering a threshold to make a failing suite pass.

## References
- `references/assertions.md`: choosing assertions, thresholds, weights, metrics and grader calibration
- `references/red-teaming.md`: plugins, strategies, data handling and scope
- `references/ci-and-release-gates.md`: CI jobs, caching, cost control, gates and storing results
- `references/datasets.md`: synthetic test data rules
- `assets/_template/`: a starter suite to copy
- promptfoo's own `promptfoo-evals` skill can be piloted alongside this one, pinned like any third-party skill (see `docs/model-policy.md`): copy `.claude/skills/promptfoo-evals` from a reviewed release tag rather than adding the marketplace, which tracks the default branch. Don't use its Cloud or Enterprise skills with client data. This skill's Sandhata rules take precedence.
