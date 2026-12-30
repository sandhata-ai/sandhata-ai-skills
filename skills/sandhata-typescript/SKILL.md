---
name: sandhata-typescript
description: >-
  Sandhata's TypeScript and JavaScript engineering standard: how to write,
  debug, test, secure and ship Node services, libraries and React or Next.js
  apps. Use when working on, or answering any question about, TypeScript or
  JavaScript code (.ts, .tsx, .js files, package.json), even if the user doesn't
  name the language. Load it before reading or changing the code, also for a
  small change or a quick question. Covers finding out why code or a test fails,
  hangs, is slow or is flaky, and fixing it; type errors; the best way to write,
  structure or type something, or to call an API many times without overloading
  it; React components, hooks and server actions; adding or upgrading an npm
  package; project setup, tsconfig, ESLint, Vitest; errors, logging,
  configuration and secrets; and reviewing TypeScript changes (for a PR or diff,
  use sandhata-code-review as well). Not for Docker image builds (use
  sandhata-docker-build), Kubernetes, visual design, or other languages in the
  same repository.
metadata:
  owner: ai-practice
  version: 0.1.1
  status: draft
  model-tier: adaptive
  adoption: optional
---

# Sandhata TypeScript standard

This applies the rules of `sandhata-python` to TypeScript, together with established TypeScript, Node and React practice. `references/sources.md` lists what came from where. It covers plain JavaScript too, but new code is TypeScript.

## Model

This skill's tier is **adaptive** (`docs/model-policy.md` in the skills repo):
- **Advanced model** (Claude Opus or Fable, or the organisation's most capable OpenAI model) for designing or planning a change, anything touching auth, tenancy, secrets, money, migrations or **concurrency**, a server action or route that changes data, a library's public types, debugging failures that aren't obvious, and multi-package refactors.
- **Standard model** (Claude Sonnet or equivalent) for well-specified changes with a clear plan: implementing a defined behaviour, a component to an agreed design, its tests, docs, config and dependency bumps.
- If a routine task turns out to touch one of the advanced areas, stop and say so. Hand it to an advanced-model agent (`sandhata-planner` to re-plan) if your tool allows, or ask the user to switch models.

## Rule zero: the repository wins

Before you write anything, **read the repo's own rules and follow them where they differ from this skill**. Look for:

- `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md` and the README of the package you're touching
- `package.json` (scripts, `engines`, `type`, workspaces) and the **lockfile, which tells you the package manager**: npm, pnpm, Yarn or Bun. Never add a second lockfile
- `tsconfig*.json`, the ESLint or Biome config, the test runner's config, CI workflows
- The framework and its **version**. Next.js, React and Vitest change behaviour between major versions, so check the installed version before relying on memory

Run the repo's own scripts (`npm run lint`, `pnpm test`, …) rather than inventing new ones. This skill covers what a repo leaves unsaid, and it's the default for new projects.

## Core rules

**Toolchain**
1. **Format with Prettier, lint with ESLint and typescript-eslint's type-checked rules,** or Biome where the repo already uses it. New projects start from `assets/eslint.config.js`. Widening rules in an existing repo is a separate change that fixes or baselines the existing findings.
2. **`strict` is on, and new projects also turn on the "Beyond strict" options** in `assets/tsconfig.json`, above all `noUncheckedIndexedAccess`. Type-check in CI: Vitest, Vite and Node remove types without checking them.
3. **Node:** use a release line in LTS, the same one in `engines`, CI and the image. A library also tests on the oldest line it supports.
4. **TypeScript 7 checks, TypeScript 6 stays installed for the tools.** typescript-eslint and others still need the 6.0 API under the name `typescript`. `references/project-setup.md` has the two `package.json` lines.

**Types**
5. **No `any`, no `!` and no `as` to silence an error.** Take data from outside as `unknown` and narrow it. An `as` that's really needed (a DOM lookup, a library's gap) has a comment that says why it's true. `@ts-expect-error` carries a reason; never use `@ts-ignore`.
6. **Validate at the boundary, with a schema.** Requests, responses, `JSON.parse`, environment variables, storage and URL parameters are `unknown` until a schema (Zod, unless the repo uses another) has parsed them. Derive the type from the schema, so there's one definition. A type annotation checks nothing at run time.
7. **Make wrong states impossible to write.** Use a union with a `kind` or `status` field rather than several optional fields, and make every `switch` on it exhaustive. Prefer unions of strings to `enum`.
8. **Annotate exported functions,** and let the compiler infer the rest. Prefer `readonly` inputs, `satisfies` over `as`, and a plain type over a clever one: if a colleague can't read it, simplify it.

**Code**
9. **Keep modules small and named for what they provide,** grouped by feature. No `utils` or `helpers` dumping ground, no barrel files (`index.ts` that only re-exports) inside an app, and no work or mutable state at import time.
10. **Throw only `Error` objects.** Give callers something to match on: a subclass with a `kind`, or a returned result where failure is a normal outcome. Never match on message text. `catch` gives you `unknown`, so narrow it.
11. **Handle an error once: rethrow it or log it, never both.** No empty `catch`. A `catch` that returns a default needs a comment that says why that's safe. Never swallow an error on a security or audit path.
12. **Give callers a generic message in the app's normal error shape,** and send the detail to the log. Never return `error.message` or a stack to an API caller, a browser or a model.
13. **Log with the app's structured logger** (`pino` for a new service), not `console`. Include the request or call ID. **Never log secrets, tokens, or personal or client data** at info or above. Hold secrets in a type that redacts itself.
14. **Every outbound call has a timeout and can be cancelled** through an `AbortSignal`. `fetch` has no overall timeout of its own, and doesn't fail on a 500: check `response.ok`. Don't follow redirects on requests that carry credentials.
15. **Configuration comes from the environment,** parsed once at startup into a typed object, with a safe local default in `.env.example`. **Secrets come from the environment or a secret manager, never from flags, code or committed files.** A service that lacks a required variable refuses to start.
16. **Anything sent to the browser is public.** That includes `NEXT_PUBLIC_` and `VITE_` variables, props passed to a client component, and source maps. Keep secrets in server-only modules.
17. **Represent money as integer minor units** (pence or cents), never as a decimal fraction. Above `Number.MAX_SAFE_INTEGER`, and for 64-bit IDs, use `bigint` or a string: `JSON.parse` rounds them silently.

**Async** (details in `references/async.md`)
18. **Every promise is awaited, returned or handed to something that handles its rejection.** `forEach` with an async callback does none of these.
19. **Run independent work together, with a limit.** No unbounded `Promise.all` over a list that users control.
20. **Don't block the event loop:** no `…Sync` calls or heavy computation while serving requests.

**React and Next.js** (details in `references/react.md`)
21. **A server action or route handler is a public endpoint.** Each one checks who's calling, whether they may do this to **this tenant's** record, and the shape of the input. Hiding a button protects nothing.
22. **Effects are for syncing with something outside React.** Calculate derived values while rendering, and do the work of a click in its handler.
23. **Every interactive element works from the keyboard and has a name.** Use `button`, `a` and `label`, not a `div` with `onClick`.

**Tests** (details in `references/testing.md`)
24. **Vitest for new projects,** otherwise the repo's runner. Test behaviour through the public API, and components as a user meets them: by role and name.
25. **Unit tests never touch the network or a real database. Integration tests** run against the real dependency, and are a separate command. A mock of the system you integrate with isn't enough on its own.
26. **Unit test coverage is 100%**, both on changed lines and for the total. A bug fix comes with a test that fails without it. Tests generate their own keys and secrets.

**Dependencies and supply chain** (details in `references/security-and-dependencies.md`)
27. **Check that the platform can't already do it, and that the package name is right,** before adding one. AI tools invent names that attackers then register. Commit the lockfile, install with `npm ci` in CI, and keep install scripts off.
28. **CI runs a secret scan, SAST (Semgrep) and `npm audit`.** An `eslint-disable` names the rule and gives its reason after `--`.
29. **Never weaken a security check, a type or an invariant to make a test pass.**

## Workflow

1. **Orient.** Apply rule zero: read the repo rules, find the lint and test scripts, and note the framework versions.
2. **Plan the change, including its tests.** For a bug, write the failing test first.
3. **Implement**, following the core rules. Keep functions small, and make side effects (I/O, network, time) injectable so they can be tested.
4. **Format, lint, type-check and test** with the repo's own scripts, for example:
   ```bash
   npm run format && npm run lint && npm run coverage
   ```
   For a change people can see, also open it in a browser and check the console for errors.
5. **Update the docs in the same change.** That covers the README or ARCHITECTURE when behaviour, endpoints, configuration or structure change, `.env.example` for new variables, and the CHANGELOG where the repo keeps one.
6. **Self-review** against the definition of done below.
7. **Independent review before push.** Follow the `sandhata-review-before-push` skill: a reviewer subagent on a different (preferably advanced) model reviews your diff. Fix every BLOCKER and MAJOR, repeat until clean, then commit and push with the review recorded in the PR.

## Definition of done (TypeScript change)

- [ ] Follows the repo's own rules, and this skill where the repo is silent
- [ ] Formatter, linter and **type check** are clean, with no new `any`, `as`, `!` or suppression without a reason
- [ ] Tests added or updated, with 100% unit test coverage. A bug fix has a regression test. The suite passes.
- [ ] Data from outside goes through a schema
- [ ] No floating promises, and outbound calls have a timeout
- [ ] No `console` in app code, no secrets or personal data in logs, errors or the browser bundle, and callers get a generic error message
- [ ] Server actions and routes check the caller, the tenant and the input
- [ ] UI changes work from the keyboard and were checked in a browser
- [ ] New environment variables are in `.env.example` and the deploy config, and new secrets are in the secret manager
- [ ] The lockfile diff is reviewed, and `npm audit` is clean
- [ ] Docs and changelog updated
- [ ] Independent pre-push review by a reviewer subagent is clean and recorded in the PR

## References: read when needed

- `references/project-setup.md`: when **creating a new project**, or changing tsconfig, ESLint, scripts, TypeScript version or Dockerfile
- `references/errors-logging-config.md`: when writing **error handling, logging, configuration, secrets, HTTP clients or servers**
- `references/async.md`: when writing or debugging **promises, concurrency limits, cancellation, hangs, slow code or shutdown**
- `references/react.md`: when writing or reviewing **React components, hooks, Next.js routes or server actions**
- `references/testing.md`: when **writing or restructuring tests, or finding a flaky one**, integration tests or coverage
- `references/security-and-dependencies.md`: when **adding or upgrading packages**, handling untrusted input, or touching CI security checks
- `references/sources.md`: where each rule comes from
- `assets/`: starting templates for a new Node project (`package.json`, `npmrc`, tsconfig, ESLint, Vitest, Prettier, `Dockerfile`)
