# Flaky tests

A flaky test passes and fails on the same code. **It may be a real bug in the product**, such as a race that users meet too. Assume that until you know better.

## 1. Look before you change anything
Read the error and the trace, video or log of the failed run. When did it start, and what was merged then? Does it always fail at the same line?

## 2. Reproduce it
Try these in order, and stop when it fails:

| Run it | If it fails here, suspect |
|---|---|
| Alone, 50 times | A race in the test or the product |
| 50 times in parallel with itself | Shared data: a fixed name, account, port or file |
| With the whole suite, in random order | State left behind by another test |
| On a slow machine: limit the CPU and the network | A wait that's missing or too short |
| In CI's image, time zone, locale and screen size | A difference in the environment |

```bash
npx playwright test tests/invoices.spec.ts --repeat-each=50 --retries=0             # in parallel
npx playwright test tests/invoices.spec.ts --repeat-each=50 --retries=0 --workers=1 # alone
npx playwright test --shuffle --retries=0
docker run --cpus=0.5 …                                                             # slow
```
For other runners, see the testing reference of the language skill.

If 50 runs pass, you haven't reproduced it, and you can't show that a change fixed it. Add logging or a trace to the test, and wait for the next failure. Say that this is where it stands.

## 3. Find the cause

| Symptom | Usual cause | Fix |
|---|---|---|
| "Not visible", "detached", or it clicked and nothing happened | The page wasn't ready: the button is there before its code has loaded | Wait for the state that shows it's ready. If a user could click too early as well, fix the page |
| Passes with a sleep | A missing wait | Wait for the condition |
| Assertion sees the old value | It looked once, or the `await` is missing | An assertion that waits. Turn on the lint rule |
| "Already exists", wrong count | Data shared between tests | New tenant and random names per test |
| Fails at midnight, at month's end or in another time zone | The real clock | Set the clock and the time zone |
| Fails in a different order | A global, cache or module that keeps state | Reset it in a fixture |
| "Connection refused", port in use | A service that wasn't ready, or a fixed port | Wait for its health check. Use port 0 |
| Only when the machine is busy | A limit on time that's too tight | Wait for the event. Never assert on milliseconds outside a load test |
| Different order in a list | No `ORDER BY`, or equal values | Fix the query. It's a product bug |

## 4. Prove the fix
Run the same reproduction again, for at least **three times as many runs as it used to take to fail**. If it failed 1 in 20, 60 clean runs are the minimum. Write both numbers in the PR.

## If you can't fix it now
Take it out of the blocking run on the day you find it: an unreliable check teaches people to ignore red.
- Open an issue with the error, the trace and the failure rate. Name an owner and a date.
- Tag the test, for example `{ tag: "@quarantine" }`. Leave tagged tests out of the blocking run with `--grep-invert @quarantine`, and run them on their own nightly.
- If the test guards auth, tenancy, money or data loss, **don't quarantine it** without a replacement. Tell the user what would go unchecked.
- After two weeks, fix it or delete it.

Don't use more retries, a longer timeout, a sleep, a looser assertion or `skip`. They hide the failure and keep the cause. The template's single retry exists to record a trace, and the run still fails.
