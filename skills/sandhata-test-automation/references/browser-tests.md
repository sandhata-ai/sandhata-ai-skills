# Browser tests

Playwright 1.66. The ideas apply to other tools too. Start from `assets/e2e/`.

## What to cover
The few journeys that must not break: signing in, the main task, paying. Everything else is cheaper as an API, component or unit test. If the suite takes longer than about 10 minutes, move tests down a level before you add machines.

## Finding elements
In this order:
1. `getByRole("button", { name: "Refund" })`
2. `getByLabel("Email")` for form fields
3. `getByText` for content that isn't interactive
4. `getByTestId`, when there's nothing a user could name

Never CSS classes, XPath or position in the page. If an element has no role or name to find it by, a screen reader can't find it either: fix the page.

Narrow down instead of taking the first match:
```ts
const row = page.getByRole("row").filter({ hasText: id });
await row.getByRole("button", { name: "Refund" }).click();
```

## Waiting
- **Use assertions that wait:** `await expect(locator).toBeVisible()`. `expect(await locator.isVisible()).toBe(true)` looks once and is flaky.
- Actions already wait until the element can be used. Don't add a wait before a click, and don't use `force: true` to get past one that's covered: a user couldn't click it.
- To wait for something that isn't on the page, use `await expect.poll(() => getStatus(id)).toBe("refunded")`.
- Don't wait for `networkidle`. Analytics and polling keep it from ever happening. Wait for what the user is waiting for.
- For time-dependent screens, set the browser's time with `page.clock`.
- **Await every call.** The template's ESLint config reports a missing `await`, fixed waits, skips and assertions that don't wait.

## Signing in
- **One test signs in through the form.** The others sign in through the API, which is what the `signedIn` fixture does. `page.request` shares its cookies with the page.
- If a new user per test is too slow, sign in once per worker and save the session with `storageState`. Tests that change data need **an account per worker**, chosen with `test.info().parallelIndex`.
- A saved session is a credential. Keep it in `.auth/`, which the template ignores.
- For SSO, don't automate the provider's sign-in page: it changes, it may forbid automation, and MFA is there to stop robots. Give the test environment its own way to start a session, and make it **impossible to turn on in production**: leave it out of the production build, or have the app refuse to start.

## Roles and tenants
Put checks of who may do what in API tests. In the browser, check only that a user without the permission doesn't see the action. To have two users in one test, open a second `browser.newContext()`.

## Other systems
- Let the browser talk to your real backend. Mocking your own API hides the bugs that browser tests exist to find.
- Replace third parties at the backend with a stub, or in the browser with `page.route`. Don't test someone else's site.
- Test error screens by making one call fail: `await page.route("**/api/refunds", (r) => r.fulfill({ status: 500 }))`.

## Page objects
Start with plain tests and fixtures. When three tests repeat the same steps, move those steps into a function or a small class named after the task (`refundInvoice`), not after the page's layout. Keep the assertions in the tests.

## Accessibility
The template runs axe on one page. Do it once per important screen and state, such as an open dialog or a form with errors. Axe finds only some problems, so also complete the main journey using the keyboard alone.

## Visual comparisons
Only for things where looks are the feature, such as a design system or a chart. Fix the browser, OS and fonts by running in the `mcr.microsoft.com/playwright` image of the same version as the package. Mask dates and other changing content. A person looks at every new baseline.

## Running in CI
- **Retries:** one, to record a trace. `failOnFlakyTests` still fails the run, so a flaky test is seen on the day it appears.
- **Traces:** `on-first-retry`. Open one with `npx playwright show-trace <file>` before you try to reproduce a failure. Traces hold request headers and page content: keep the artifact for a few days, and never attach one to a public issue.
- **Workers:** start with 2 and increase while the results stay stable. For a long suite, split it with `--shard=1/3`. Every shard is a billed job.
- **Browsers:** install only what you use (`npx playwright install --with-deps chromium`). Chromium on every run is enough for most apps. Run WebKit and Firefox nightly, if your users have them.
- A cached browser download is seldom faster than a new one.
- Set `globalTimeout` below the job's own time limit, so you get a report instead of a killed job.

## Tests written by an agent
Open the page and look at it before writing locators. Don't guess them from the source. Generated tests, including those from Playwright's own test agents, need the same proof as any other: see it fail, then run it 20 times. An agent that "heals" a failing test by changing its assertion may have just hidden a real bug: find out first whether the product or the test is wrong.
