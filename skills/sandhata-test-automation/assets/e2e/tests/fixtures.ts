import { randomUUID } from "node:crypto";

import { test as base, expect, type APIRequestContext } from "@playwright/test";

export interface Account {
  email: string;
  password: string;
}

// Test traffic must not follow a redirect to another host. With 0, a redirect fails the check.
export const stay = { maxRedirects: 0 };

/** ADAPT: create a new tenant with one user, through the app's own API. */
async function signUp(request: APIRequestContext): Promise<Account> {
  const account = { email: `e2e-${randomUUID()}@example.test`, password: randomUUID() };
  await expect(await request.post("/api/signup", { data: account, ...stay })).toBeOK();
  return account;
}

/** ADAPT: sign in, and leave the session in the request context's cookies. */
async function signIn(request: APIRequestContext, account: Account): Promise<void> {
  await expect(await request.post("/api/signin", { data: account, ...stay })).toBeOK();
}

interface Fixtures {
  /** A new tenant for this test alone, not signed in yet. */
  account: Account;
  /** Signs `page` and `page.request` in as `account`, without the sign-in form. */
  signedIn: Account;
  /** API access as a user of another tenant. */
  otherTenant: APIRequestContext;
}

export const test = base.extend<Fixtures>({
  account: async ({ request }, use) => {
    await use(await signUp(request));
  },
  signedIn: async ({ page, account }, use) => {
    await signIn(page.request, account); // shares its cookies with the page
    await use(account);
  },
  otherTenant: async ({ playwright, baseURL }, use) => {
    const request = await playwright.request.newContext({ ...(baseURL && { baseURL }) });
    await signIn(request, await signUp(request));
    await use(request);
    await request.dispose();
  },
});

export { expect };
