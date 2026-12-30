import { defineConfig } from "vitest/config";

// TypeScript tests in src/ and tests/integration/. A test anywhere else doesn't run.
const TESTS = "**/*.{test,spec}.{ts,tsx,mts}";

export default defineConfig({
  test: {
    projects: [
      { test: { name: "unit", include: [`src/${TESTS}`] } },
      // Needs the real dependency, so it isn't part of `npm test`.
      { test: { name: "integration", include: [`tests/integration/${TESTS}`] } },
    ],
    coverage: {
      provider: "v8",
      // Without include, a file that no test imports is missing from the total.
      // ADAPT: every folder that holds source. "0/0" in the report means nothing was measured.
      include: ["src/**/*.{ts,tsx,mts}"],
      // main.ts is the only file left out. Keep it thin.
      exclude: [`src/${TESTS}`, "src/main.ts"],
      reporter: ["text", "lcov"],
      thresholds: { 100: true },
    },
  },
});
