# Testing standard

## Layout
- Unit tests sit next to the code, as `<file>.test.ts` or `.test.tsx`. The config also picks up `.spec` files.
- Integration tests sit in `tests/integration/`, and browser tests in `tests/e2e/`.
- `assets/vitest.config.ts` runs the first two as separate projects. `npm test` runs only the unit tests.

## Unit tests

```ts
test.each([
  { name: "within the charge", charged: 500, refund: 200, ok: true },
  { name: "over the charge", charged: 500, refund: 501, ok: false },
])("a refund $name returns ok: $ok", ({ charged, refund, ok }) => {
  expect(checkRefund(charged, refund).ok).toBe(ok);
});
```

- **No network, no database, no real clock.** A server on `127.0.0.1` with port 0 is fine. So is MSW, with `onUnhandledRequest: "error"`.
- **Name tests after behaviour,** and assert on results, not on which calls were made.
- **Pass fakes in as arguments.** `vi.mock` replaces a whole module by its path, breaks when files move, and hides a changed signature. Keep it for what you can't inject.
- Always `await` an assertion on a promise: `await expect(work).rejects.toThrow(...)`.
- Fake the clock with `vi.useFakeTimers()`, and restore it in `afterEach`. Use `advanceTimersByTimeAsync` when promises are involved.
- Avoid snapshots of whole components. Nobody reads the diff, so they get updated without a thought.
- For parsers and money, add property-based tests with `fast-check`.
- Vitest doesn't check types. `npm run lint` does, tests included.

## Components
- Use Testing Library with `user-event`. Find elements as a user does: `getByRole("button", { name: "Refund" })`, then label, then text. A test ID is the last resort. If there's no role to find, that's usually an accessibility bug.
- Wait with `findBy…` or `waitFor`, never with a sleep.
- Cover the loading, empty and error states, and what a user **without** the permission sees.
- jsdom has no layout, so test scrolling, drag and focus order in a real browser.
- Test server actions and route handlers as functions: signed out, wrong tenant, bad input, upstream failure, success.

## Integration tests
Run against the **real dependency**, such as a migrated throwaway Postgres. Read its address from the environment, and **fail when it's missing**: a skipped test hasn't passed. **Create keys and secrets inside the test,** and clean up every row and file. `npm run test:integration` fails when it finds no tests, and the lint rules refuse `.skip`, `.only`, `.skipIf`, `.runIf` and `.todo`, because a run in which everything is skipped still passes.

## Browser tests
Keep them to the few journeys that must not break: sign in, the main task, payment. Use Playwright with role locators and its waiting assertions (`await expect(locator).toBeVisible()`), a new user or tenant per test, and a trace on failure. Never `waitForTimeout`. `sandhata-test-automation` has a template and covers API and load tests too, and `sandhata-ci-efficiency` says when to run them.

## Coverage

**The Sandhata standard is 100% unit test coverage**, on the changed lines and for the total. `npm run coverage` checks lines, branches, functions and statements:
- `include` lists the source. Without it, Vitest leaves out every file that no test imports. **Name every folder that holds source:** if none matches, the report shows `0/0` and passes.
- Leave out only `src/main.ts`. In Next.js, also files that hold nothing but configuration.
- If a line can't be tested, change the design rather than adding a `v8 ignore` comment.
- The untested `catch` is the usual gap. Test it with a fake that rejects, because that's the path that breaks in production.
- An older repo below 100% keeps a floor that only goes up, and covers every changed line.

For the changed lines, use the `sandhata-code-review` coverage gate:

```bash
python3 <skills>/sandhata-code-review/scripts/coverage_gate.py --report coverage/lcov.info --base origin/main
```

Add `--path-prefix apps/web` when the package isn't at the root of the repo. The gate counts **lines only**: an arrow function that nothing calls can still pass it, so it adds to `npm run coverage` and doesn't replace it.

- Every covered line needs an assertion on its behaviour. Running it isn't testing it.
- Changes to auth or multi-tenant scoping include a test that **another tenant's user can't reach the data**.

## Regression and flakiness
- A bug fix includes a test that **fails on the old code**. Say so in the PR.
- To reproduce a flaky test, run it alone, then many times, then in random order, then on a slow machine:

```bash
for i in $(seq 20); do npx vitest run --project unit src/sync.test.ts || break; done
npx vitest run --project unit --sequence.shuffle --maxWorkers=1
```

- The usual causes: an assertion that isn't awaited, a real timer or date, state left in a module, a shared port or row, a time limit too tight for a busy runner. Find which one it is before you change anything.
- Fix a flaky test. Don't retry it, and don't just raise its timeout.
