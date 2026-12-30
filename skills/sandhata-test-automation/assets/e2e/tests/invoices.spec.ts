// ADAPT: one example of each kind of test most apps need. Replace the invoice with your own data.
import AxeBuilder from "@axe-core/playwright";
import type { APIRequestContext } from "@playwright/test";

import { expect, stay, test } from "./fixtures.ts";

/** Set-up goes through the API: it's faster, and one screen's bug then fails one test. */
async function createInvoice(request: APIRequestContext): Promise<string> {
  const response = await request.post("/api/invoices", { data: { amount: 1250 }, ...stay });
  await expect(response).toBeOK();
  const { id } = (await response.json()) as { id: string };
  return id;
}

async function getStatus(request: APIRequestContext, id: string): Promise<string> {
  const response = await request.get(`/api/invoices/${id}`, stay);
  const { status } = (await response.json()) as { status: string };
  return status;
}

test("a user signs in through the form", async ({ page, account }) => {
  await page.goto("/");
  await page.getByLabel("Email").fill(account.email);
  await page.getByLabel("Password").fill(account.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Invoices" })).toBeVisible();
});

test.describe("signed in", () => {
  test.beforeEach(async ({ page, signedIn }) => {
    expect(signedIn.email).toContain("@"); // asking for the fixture signs the page in
    await page.goto("/invoices");
  });

  test("a user refunds an invoice", async ({ page }) => {
    const id = await createInvoice(page.request);
    await page.reload();
    const row = page.getByRole("row").filter({ hasText: id });
    await row.getByRole("button", { name: "Refund" }).click();
    await expect(row.getByRole("cell", { name: "Refunded" })).toBeVisible();
    // The screen can say so before the server does. Check what was saved.
    await expect.poll(() => getStatus(page.request, id)).toBe("refunded");
  });

  test("another tenant can't read or refund the invoice", async ({ page, otherTenant }) => {
    const id = await createInvoice(page.request);
    expect((await otherTenant.get(`/api/invoices/${id}`, stay)).status()).toBe(404);
    expect((await otherTenant.post(`/api/invoices/${id}/refund`, stay)).status()).toBe(404);
    expect(await getStatus(page.request, id)).toBe("paid");
  });

  test("the invoice page has no detectable accessibility problems", async ({ page }) => {
    await createInvoice(page.request);
    await page.reload();
    await expect(page.getByRole("button", { name: "Refund" })).toBeVisible();
    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});
