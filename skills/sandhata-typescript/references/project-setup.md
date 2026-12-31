# Project setup

## Choose the shape

| Kind | Layout |
|---|---|
| **Service or CLI** | `src/main.ts` (a few lines), everything else in `src/<feature>/` |
| **Library** | `src/index.ts` is the public API, listed in `exports`. This is the one place for a file that only re-exports |
| **Next.js** | `app/` for routes only, `features/<name>/` for the product, `shared/` for what several features use, `server/` for server-only code |

Let imports go one way: `app` → `features` → `shared`. Enforce it with ESLint's `no-restricted-imports`, because nobody remembers it in review. An import cycle means the boundary is in the wrong place.

In a monorepo, use the package manager's workspaces, with one lockfile at the root.

## New Node project: steps

```bash
cp <skill>/assets/{package.json,tsconfig.json,tsconfig.build.json,eslint.config.js,vitest.config.ts} .
cp <skill>/assets/npmrc .npmrc
cp <skill>/assets/prettierrc.json .prettierrc.json
cp <skill>/assets/prettierignore .prettierignore
npm install
```

1. Set the name, and the Node version in `engines`, `@types/node` and the `Dockerfile`: the same major version in all three.
2. Add `src/main.ts`, a feature and its tests.
3. Add `.env.example` with a safe local default for every variable, and put `.env`, `dist/`, `coverage/` and `node_modules/` in `.gitignore`.
4. For a container, start from `assets/Dockerfile` and use the pipeline in `sandhata-docker-build`. In its `.dockerignore`, allow `package.json`, `package-lock.json`, `.npmrc`, `tsconfig*.json` and `src/`.
5. For CI, use the template in `sandhata-ci-efficiency` with these steps: `npm ci`, `npm run lint`, `npm run coverage`, `npm run audit`. `coverage` already runs the unit tests.
6. If it serves an HTTP API, generate and commit its `openapi.json`, and check it in CI: `openapi-setup.md` in `sandhata-api-design` has the steps.

For Next.js or Vite, create the app with its own generator, then add the "Beyond strict" options, the ESLint rules, `.npmrc` and the scripts below. Change `include` in `vitest.config.ts` to your folders (`app/`, `features/`, …). If it matches nothing, coverage passes without measuring anything.

## Scripts

The same names as other Sandhata repos, so people, CI and AI agents all run the same thing:

| Script | Does |
|---|---|
| `format` | Prettier, writing the changes |
| `lint` | Format check, type check and ESLint: exactly what CI runs |
| `test` | Unit tests |
| `coverage` | Unit tests, and fails below 100% |
| `test:integration` | Integration tests. Fails if there are none |
| `audit` | Known vulnerabilities and registry signatures |

## TypeScript 7 next to 6

TypeScript 7 is a native rewrite and checks much faster. The npm package `typescript` is version 7, but typescript-eslint and other tools still load the TypeScript 6 API from a package of that name (checked December 2026). Install both, as Microsoft suggests:

```json
"@typescript/native": "npm:typescript@7.1.2",
"typescript": "npm:@typescript/typescript6@6.0.2"
```

`tsc` is then version 7, `tsc6` is version 6, and `import "typescript"` gives the tools what they expect. Drop the alias once typescript-eslint's supported range includes 7.

When you upgrade an older project, these are now errors or have new defaults: `baseUrl` is gone (write `paths` relative to the tsconfig), `moduleResolution: node` is gone (use `nodenext` or `bundler`), `types` starts empty (list `"node"`), and `rootDir` defaults to the tsconfig's folder. Go to 6 first, fix its deprecations, then to 7.

## Running TypeScript in Node

Node 24.12 and later runs `.ts` files by removing the types, so development needs no build step: `node --watch src/main.ts`. It has limits, which `assets/tsconfig.json` enforces:
- No `enum`, namespaces with code, or constructor parameter properties (`erasableSyntaxOnly`). Decorators and `.tsx` don't work either.
- Imports name the real file: `import { run } from "./app.ts"`. The build rewrites it to `.js`.
- `paths` aliases don't work. In a service, use relative imports. `#` imports in `package.json` do work, but the compiler doesn't rewrite them, so one that points to `src/` breaks in an image that has only `dist/`.
- **Node checks no types,** and refuses `.ts` files inside `node_modules`. So ship compiled JavaScript, and type-check in CI.

## Keep `main` thin

`main.ts` is the only file left out of the coverage total, and the only one that may read `process.env` or end the process. It connects the process to a `run` function that can be tested:

```ts
const log = pino();
const stop = new AbortController();
for (const name of ["SIGINT", "SIGTERM"] as const) {
  process.once(name, () => {
    stop.abort();
    // Shorter than the platform's grace period. unref: don't stay alive just for this.
    setTimeout(() => process.exit(1), 10_000).unref();
  });
}
try {
  const config = loadConfig(process.env);
  log.level = config.LOG_LEVEL;
  await run(config, log, stop.signal);
} catch (error) {
  log.fatal({ err: error }, "fatal");
  process.exitCode = 1;
}
```

`assets/eslint.config.js` catches the usual ways round both restrictions, though not `globalThis.process`.

## React lint rules

Add `eslint-plugin-react-hooks` and `eslint-plugin-jsx-a11y` for `.tsx` files. In December 2026, jsx-a11y works with ESLint 10 but doesn't declare it, so npm refuses to install it until `package.json` has:

```json
"overrides": { "eslint-plugin-jsx-a11y": { "eslint": "$eslint" } }
```

`eslint-config-next` brings its own copies of both, and plugins that don't declare ESLint 10 either. Use the ESLint version that the Next.js release supports.

## Publishing a library

- Set `exports`, `types` and `files`, and turn on `declaration` in the build. Run `publint` and `@arethetypeswrong/cli` on the result of `npm pack`.
- Put frameworks the user already has, such as React, in `peerDependencies`.
- `ignore-scripts=true` in `.npmrc` also skips your own `prepack` and `prepublishOnly`, so run the build as its own step before `npm pack` or `npm publish`.
- Publish from CI with trusted publishing (OIDC) and provenance, not from a laptop with a long-lived token.
