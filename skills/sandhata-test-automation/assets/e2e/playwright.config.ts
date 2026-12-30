import { defineConfig, devices } from "@playwright/test";

const ci = Boolean(process.env["CI"]);
const baseURL = process.env["E2E_BASE_URL"] ?? "http://127.0.0.1:8000";
const { hostname } = new URL(baseURL);
const local = ["127.0.0.1", "localhost"].includes(hostname);

// These tests create users and change data. Any other host has to be named on purpose.
if (!local && process.env["E2E_ALLOW_HOST"] !== hostname) {
  throw new Error(`Refusing to test ${hostname}. If it is a test environment, set E2E_ALLOW_HOST.`);
}

export default defineConfig({
  testDir: "./tests",
  fullyParallel: true,
  forbidOnly: ci,
  // One retry in CI, only to record a trace. A test that needed it still fails the run.
  retries: ci ? 1 : 0,
  failOnFlakyTests: ci,
  // ADAPT to the runner and the suite
  ...(ci && { workers: 2, globalTimeout: 15 * 60_000 }),
  reporter: ci ? [["github"], ["html", { open: "never" }]] : "list",
  use: { baseURL, trace: "on-first-retry" },
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        // The browser reaches only the app, so a redirect can't take a test elsewhere. Firefox and
        // WebKit don't have this option.
        // ADAPT: for a sign-in provider or CDN the app needs, add ", EXCLUDE login.example.test".
        launchOptions: { args: [`--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE ${hostname}`] },
      },
    },
  ],
  // ADAPT: how to start the app with a throwaway database. Not used for a deployed environment.
  ...(local && {
    webServer: {
      command: process.env["E2E_START"] ?? "uvicorn app.main:app --port 8000",
      cwd: "../..",
      url: new URL("/healthz", baseURL).href,
      // Whatever already listens on the port may use a shared database, or be a tunnel to a
      // deployed system. Reuse it only if you know what it is.
      reuseExistingServer: process.env["E2E_REUSE_SERVER"] === "1",
    },
  }),
});
