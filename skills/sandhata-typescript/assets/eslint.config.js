// Sandhata starting ESLint config. Prettier owns the formatting, so there are no style rules here.
import js from "@eslint/js";
import vitest from "@vitest/eslint-plugin";
import { defineConfig, globalIgnores } from "eslint/config";
import tseslint from "typescript-eslint";

export default defineConfig([
  globalIgnores(["dist/", "coverage/"]),
  { linterOptions: { reportUnusedDisableDirectives: "error" } },
  js.configs.recommended,
  {
    files: ["**/*.{ts,tsx,mts,cts}"],
    extends: [tseslint.configs.strictTypeChecked],
    languageOptions: { parserOptions: { projectService: true } },
    rules: {
      "@typescript-eslint/consistent-type-imports": "error",
      // `as` that narrows is a guess. Use a schema, or a disable comment that says why it's true.
      "@typescript-eslint/no-unsafe-type-assertion": "error",
      // A new member of a union must be handled everywhere it's switched on.
      "@typescript-eslint/switch-exhaustiveness-check": [
        "error",
        { considerDefaultExhaustiveForUnions: false },
      ],
      // A thrown promise rejection needs a stack that includes this function.
      "@typescript-eslint/return-await": ["error", "in-try-catch"],
      "@typescript-eslint/no-confusing-void-expression": ["error", { ignoreArrowShorthand: true }],
      "@typescript-eslint/restrict-template-expressions": ["error", { allowNumber: true }],
    },
  },
  {
    files: ["src/**"],
    rules: {
      "no-console": "error",
      "no-restricted-properties": [
        "error",
        { object: "process", property: "env", message: "Read configuration once, in main.ts." },
        { object: "process", property: "exit", message: "Only main.ts ends the process." },
      ],
      "no-restricted-imports": [
        "error",
        ...["node:process", "process"].map((name) => ({
          name,
          importNames: ["env", "exit"],
          message: "Only main.ts reads the environment or ends the process.",
        })),
      ],
    },
  },
  {
    files: ["src/main.ts"],
    rules: { "no-restricted-properties": "off", "no-restricted-imports": "off" },
  },
  { files: ["**/*.jsx"], languageOptions: { parserOptions: { ecmaFeatures: { jsx: true } } } },
  {
    files: ["**/*.{test,spec}.{ts,tsx,mts}"],
    extends: [vitest.configs.recommended],
    rules: {
      "vitest/no-disabled-tests": "error",
      "vitest/no-focused-tests": "error",
      "no-restricted-syntax": [
        "error",
        ...[
          "MemberExpression[property.name=/^(skipIf|runIf|todo)$/]:matches([object.name=/^(test|it|describe|suite)$/], [object.object.name=/^(test|it|describe|suite)$/])",
          "CallExpression[callee.name=/^(test|it|describe|suite)$/] > ObjectExpression > Property[key.name=/^(skip|todo)$/]",
        ].map((selector) => ({ selector, message: "A skipped test hasn't passed." })),
      ],
      // Tests build partial fakes and read untyped results.
      "@typescript-eslint/no-unsafe-type-assertion": "off",
    },
  },
]);
