// A missing `await` is the most common cause of a flaky browser test, so the linter looks for it.
import playwright from "eslint-plugin-playwright";
import { defineConfig, globalIgnores } from "eslint/config";
import tseslint from "typescript-eslint";

export default defineConfig([
  globalIgnores(["test-results/", "playwright-report/"]),
  {
    files: ["**/*.ts"],
    extends: [tseslint.configs.recommendedTypeChecked, playwright.configs["flat/recommended"]],
    languageOptions: { parserOptions: { projectService: true } },
    rules: {
      "playwright/no-focused-test": "error",
      "playwright/no-skipped-test": ["error", { disallowFixme: true }],
      "playwright/no-wait-for-timeout": "error",
      "playwright/no-networkidle": "error",
      "playwright/no-force-option": "error",
      "playwright/prefer-web-first-assertions": "error",
      "playwright/expect-expect": "error",
    },
  },
]);
