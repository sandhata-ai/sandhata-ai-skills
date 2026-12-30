---
name: sandhata-test-automation
description: >-
  Sandhata's standard for testing a whole system: browser (end-to-end, UI),
  API, webhook, accessibility and load tests, by default with Playwright, Schemathesis and k6.
  Use when the user asks to write, fix, plan or speed up such tests; what to
  test, at which level, before a launch, or whether something is tested enough;
  how many users, calls or requests a system can take, or whether it will cope;
  to check that an API matches its OpenAPI spec, or that one customer or role
  can't reach another's data; about a browser test that is flaky, slow or fails
  only in CI; or for test data, test accounts or a test environment. Load it
  before reading the code or answering, also for a quick question, and before
  sending test traffic to any deployed system. Load the skill for the language
  as well. Not for unit tests alone (use the language skill), prompt and model
  quality (use sandhata-promptfoo-evals), CI minutes in general (use
  sandhata-ci-efficiency) or reviewing a PR (use sandhata-code-review).
metadata:
  owner: ai-practice
  version: 0.1.0
  status: draft
  model-tier: adaptive
  adoption: optional
---

# Test automation

**The rule:** test each risk at the cheapest level that can catch it, make every test fail only when the product is wrong, and never send test traffic to a system without knowing whose it is.

## Model

This skill's tier is **adaptive** (`docs/model-policy.md` in the skills repo):
- **Advanced model** for a test strategy, load test design and reading its results, tests of auth, tenancy or money, and a flaky test whose cause isn't obvious.
- **Standard model** for adding tests to a suite that works, page by page or endpoint by endpoint.

## Rule zero: the repository wins

Before you write anything, read the repo's own rules (`AGENTS.md`, `CONTRIBUTING.md`), the existing tests, their config and the CI workflow. **Use the framework that's there.** Don't add Playwright next to a working Cypress suite, or k6 next to Locust, unless the user asks for a migration. The tools below are the defaults for a repo that has none.

## Safety first: where the tests may run

Browser, API and load tests send real requests. They create, change and delete data, send email and cost money.

1. **Use a throwaway environment:** the app started locally or in CI, with its own empty database. Next best is a test environment that nobody else depends on.
2. **Never run them against production.** The one exception is a small read-only smoke test after a deploy, with its own test tenant, agreed with the service's owner.
3. **Check the target before every run.** Read the base URL and say where the traffic will go. The browser and load templates refuse any host that isn't local until it's named on purpose, and the Schemathesis template is pinned to a local address. Keep these checks, and don't set an override yourself: ask the user. They can't tell that `localhost` is a port-forward to a deployed system, or that the local app uses a shared database, so check both. Don't follow redirects to another host.
4. **Load tests need the owner's agreement for anything that isn't local,** in writing, with a time window. That includes shared test environments and the cloud provider's own rules. Never load a third party.
5. **Stub what costs money or reaches people:** payment, email, SMS, telephony, LLM and speech providers.
6. **Synthetic data only.** No copy of production data and no real person's account. Use reserved domains such as `example.test`. See `sandhata-secure-ai-usage`.
7. **Credentials come from the environment,** and belong to test accounts. Sessions, traces, videos and reports contain cookies and page content: keep them out of git (Schemathesis writes `.schemathesis/`), and give CI artifacts a short retention.

## Choose the level

Take the risks of the change one at a time, and put each at the **first** level that can catch it.

| Level | Catches | How many |
|---|---|---|
| **Unit** (language skill) | Logic, edge cases, error paths. 100% coverage | Most |
| **Integration** (language skill) | Our code with the real database, queue or service: queries, migrations, transactions | One per interaction |
| **API** | Status codes, validation, **sign-in, permissions and tenancy**, the documented schema | Every endpoint |
| **Browser** | The parts work together for a user: sign in, the main task, payment | A handful of journeys |
| **Load** | Response times, limits, leaks and recovery under traffic | The few paths that carry the traffic |

- A rule that has ten cases gets ten unit tests and one browser test, not ten browser tests.
- If a browser test finds a bug that a unit test could have found, add the unit test.
- **Changes to auth or tenancy always get an API test in which another tenant's user tries it and fails.** Check that nothing changed as well as the status code.
- Say what you leave untested, and why.

## Rules for every test

1. **Independent.** Each test creates what it needs, works alone, in any order and in parallel. No test uses what another one left behind.
2. **A new tenant or user per test,** with random names. This beats cleaning up: a failed run leaves nothing that can break the next.
3. **Set up through the API, not the UI.** Only the test of a screen goes through that screen.
4. **Wait for a condition, never for a time.** No `sleep`, no `waitForTimeout`.
5. **Assert the outcome a user or caller cares about.** After a change, check that it was saved, not only that the screen says so.
6. **See it fail once.** Break the code, or run it on the version with the bug. A test that has never failed proves nothing.
7. **A skipped test hasn't passed.** A suite that runs nothing fails. So does one whose dependency is missing.
8. **Never weaken a test to get a green run:** no deleted assertion, longer timeout, retry or skip in place of finding the cause.
9. **Name it after the behaviour:** "another tenant can't refund the invoice".

## Workflow

1. **Orient.** Apply rule zero. Find out how the app starts, how it signs users in, and what's already covered.
2. **List the risks and choose levels,** with the table above. For more than a few tests, show the user the list before writing them.
3. **Write one test through to the end** and get it stable before adding others.
4. **Prove it.** See it fail for the right reason, then run it 20 times in parallel:
   ```bash
   npm run test:repeat -- tests/invoices.spec.ts
   ```
5. **Put it in CI at the right point** (below).
6. **Independent review before push,** with `sandhata-review-before-push`.

### Templates

| Copy | To | For |
|---|---|---|
| `assets/e2e/` | `tests/e2e/`, with `npmrc` and `gitignore` renamed to `.npmrc` and `.gitignore` | Playwright, as a small project of its own, for an app in any language |
| `assets/schemathesis.toml` | The API's folder | Checking the API against its OpenAPI schema |
| `assets/load/load.js` | `tests/load/` | k6 |

Adapt every line marked `ADAPT`. Look up current versions, and leave out releases younger than three days. Commit the lockfile. If the repo root is a JavaScript or TypeScript project, exclude `tests/e2e/` in its `tsconfig.json`, ESLint config, `.prettierignore` and test runner, because that folder has its own tools and dependencies.

### When each runs

`sandhata-ci-efficiency` decides. The usual result:

| Point | Run |
|---|---|
| Before pushing, on your machine | The browser tests that the change touches |
| PR | Unit, integration and API tests for the areas that changed. No browser suite |
| After merge, before the deploy | All API and browser tests. A failure blocks the release |
| After the deploy | A read-only smoke test |
| Nightly or weekly | Longer Schemathesis runs, other browsers |
| Before a launch, or a change to capacity or a hot path | Load tests |

## Definition of done

- [ ] Each risk has a test at the lowest level that catches it, and the gaps are named
- [ ] Every new test was seen to fail, and passed 20 runs in a row
- [ ] Auth and tenancy: refused when signed out, with the wrong role, and for another tenant
- [ ] No fixed waits, skips, `.only`, or dependence on order
- [ ] Safe target, synthetic data, no credentials in code, sessions and reports ignored by git
- [ ] Runs in CI at the right point, blocks what it should, and fails when it runs nothing
- [ ] Load tests: targets agreed beforehand, results recorded with version, environment and load
- [ ] Independent pre-push review is clean and recorded in the PR

## Output contract

```
Covered: refund (browser), refund permissions and tenancy (API, 5 cases), amount rules (unit, 9 cases)
Seen to fail: all 15, by removing the tenant check and the amount check
Stability: 20 of 20 parallel runs, 41 s
Target: local app, throwaway database
Not covered: the provider's refund webhook, no sandbox available
```
Report what you ran and what you saw. If you couldn't run a test, say so.

## References: read when needed

- `references/browser-tests.md`: when writing or changing **Playwright or other UI tests**, sign-in, accessibility or visual checks
- `references/api-tests.md`: when testing **endpoints, permissions, webhooks, or a contract** between services
- `references/load-tests.md`: before **planning, running or reading a load test**, including streaming and voice
- `references/flaky-tests.md`: when a test **fails now and then, only in CI, or only with others**
- `references/sources.md`: where the advice comes from
