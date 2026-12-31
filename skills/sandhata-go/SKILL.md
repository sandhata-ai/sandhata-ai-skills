---
name: sandhata-go
description: >-
  Sandhata's Go (Golang) engineering standard: how to write, debug, test, lint,
  secure and ship Go code (services, libraries, CLIs) the Sandhata way. Use when
  working on, or answering any question about, Go code (.go files, go.mod), even
  if the user doesn't mention Go. Load it before answering, also for a quick
  question. Covers writing or changing code; finding bugs, failing or flaky
  tests, data races, hangs and goroutine leaks; the best way to write, structure
  or pass something, or to run work concurrently with a limit; adding a module
  dependency; setting up a new Go project or golangci-lint; goroutines, channels
  and context; errors, logging, configuration and secrets; and reviewing Go
  changes (for a PR or diff, use sandhata-code-review as well). Not for the
  Docker build pipeline (use sandhata-docker-build) or for other languages in
  the same repository.
metadata:
  owner: ai-practice
  version: 0.1.2
  status: draft
  model-tier: adaptive
  adoption: optional
---

# Sandhata Go standard

This applies the rules of `sandhata-python` to Go, together with established Go practice. `references/sources.md` lists what came from where.

## Model

This skill's tier is **adaptive** (`docs/model-policy.md` in the skills repo):
- **Advanced model** (Claude Opus or Fable, or the organisation's most capable OpenAI model) for designing or planning a change, anything touching auth, tenancy, secrets, money, migrations or **concurrency**, `unsafe` or cgo, debugging failures that aren't obvious, and multi-package refactors.
- **Standard model** (Claude Sonnet or equivalent) for well-specified changes with a clear plan: implementing a defined behaviour, writing its tests, docs, config and dependency bumps.
- If a routine task turns out to touch one of the advanced areas, stop and say so. Hand it to an advanced-model agent (`sandhata-planner` to re-plan) if your tool allows, or ask the user to switch models.

## Rule zero: the repository wins

Before you write anything, **read the repo's own rules and follow them where they differ from this skill**. Look for:

- `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md` and the README of the module you're touching
- `go.mod` (the `go` line decides which language features you may use), `go.work`, `vendor/`
- `.golangci.yml`, `Makefile`, CI workflows, code generation (`//go:generate`)

Run the repo's own commands (`make lint test`, …) rather than inventing new ones. This skill covers what a repo leaves unsaid, and it's the default for new projects.

## Core rules

**Toolchain**
1. **Format with `gofmt` and `goimports`,** through `golangci-lint fmt`. Formatting isn't up for discussion in review.
2. **Lint with golangci-lint,** configured in the repo and **pinned** to one version everywhere it runs. Upgrading it is its own PR. New projects start from `assets/golangci.yml`. Widening rules in an existing repo is a separate change that fixes or baselines the existing findings.
3. **Go version:** use a release the Go team still supports (the latest two). A service sets it to match its build image. A library sets the oldest version it's tested on.
4. **Write modern Go for the version in `go.mod`.** Models tend to produce older idioms. Use `any`, `min`/`max`, `slices`, `maps`, `for i := range n`, `errors.Join`, typed atomics and `log/slog`; from 1.24 `os.Root` and `t.Context()`; from 1.25 `WaitGroup.Go` and `testing/synctest`; from 1.26 `errors.AsType`; from 1.27 the standard `uuid` package and `encoding/json/v2`. Never use a feature newer than the `go` line.

**Code**
5. **Keep packages small and named for what they provide.** No `util`, `common` or `helpers`. Put everything that isn't public API under `internal/`. Avoid package-level mutable state and `init()`.
6. **Accept interfaces, return concrete types.** Define a small interface where it's **used**, when there's a second implementation or a test needs one. Pass dependencies in through a constructor.
7. **Document every exported name** with a comment that starts with that name. Elsewhere, comment only when the code can't explain itself. **No issue or PR numbers in code comments.**
8. **Handle every error once: return it or log it, never both.** Add context with `fmt.Errorf("load tenant: %w", err)`. Match with `errors.Is` and `errors.As`, never on text. Use `%v` instead of `%w` when callers mustn't depend on the cause. Never discard an error with `_` without a comment that says why.
9. **Don't panic for expected failures.** Only `main` may exit the process. Use the two-value form of type assertions (`v, ok := x.(T)`).
10. **Give callers a generic message in the app's normal error shape,** and send the detail to the log. Never return `err.Error()` to an API caller or a model. Never swallow an error on a security or audit path.
11. **Log with `log/slog`, don't print.** Include the request or call ID. **Never log secrets, tokens, or personal or client data** at INFO or above. Hold secrets in a type that redacts itself.
12. **Every outbound call has a timeout and takes a `context.Context`.** Never use `http.DefaultClient` or `http.Get`: they have no timeout. Don't follow redirects on requests that carry credentials. Set timeouts on `http.Server` too.
13. **Configuration comes from the environment,** read once at startup into a typed struct, with a safe local default in `.env.example`. **Secrets come from the environment or a secret manager, never from flags, code or committed files.** A service that lacks a required variable refuses to start.
14. **Represent money as `int64` minor units** (pence or cents), never as a float. Check for overflow before narrowing an integer.

**Concurrency** (details in `references/concurrency.md`)
15. **Every goroutine has an owner, a way to stop and somewhere for its error to go.** Know all three before writing `go`. Prefer `errgroup` with a limit.
16. **`ctx` is the first parameter,** is never stored in a struct, and is passed on, not replaced with `context.Background()`.
17. **Tests run with `-race`,** in CI as well.

**Tests** (details in `references/testing.md`)
18. **Use the standard `testing` package** with table-driven subtests. Follow the repo if it already uses testify.
19. **Unit tests never touch the network or a real database. Integration tests** run against the real dependency, and are skipped unless an opt-in environment variable is set. A mock of the system you integrate with isn't enough on its own.
20. **Unit test coverage is 100%**, both on changed lines and for the total. A bug fix comes with a test that fails without it.
21. **Tests generate their own keys and secrets.** Never use real credentials, even in fixtures.

**Dependencies and supply chain** (details in `references/security-and-dependencies.md`)
22. **Prefer the standard library.** Commit `go.sum`, run `go mod tidy`, and review both files' diffs like code.
23. **CI runs a secret scan, SAST (Semgrep and gosec) and `govulncheck`.** A suppression (`//nolint:gosec // reason`) names the linter and carries its reason on the same line.
24. **Never weaken a security check or invariant to make a test pass.** `unsafe`, cgo and `InsecureSkipVerify` need an advanced-model review and a written reason.

## Workflow

1. **Orient.** Apply rule zero: read the repo rules, find the lint and test commands, and note the Go version.
2. **Plan the change, including its tests.** For a bug, write the failing test first.
3. **Implement**, following the core rules. Keep functions small, and make side effects (I/O, network, time) injectable so they can be tested.
4. **Format, lint and test** with the repo's own commands, for example:
   ```bash
   make format lint test
   ```
5. **Update the docs in the same change.** That covers the README or ARCHITECTURE when behaviour, endpoints, configuration or structure change, `.env.example` for new variables, and the CHANGELOG where the repo keeps one.
6. **Self-review** against the definition of done below.
7. **Independent review before push.** Follow the `sandhata-review-before-push` skill: a reviewer subagent on a different (preferably advanced) model reviews your diff. Fix every BLOCKER and MAJOR, repeat until clean, then commit and push with the review recorded in the PR.

## Definition of done (Go change)

- [ ] Follows the repo's own rules, and this skill where the repo is silent
- [ ] `golangci-lint fmt --diff` and `golangci-lint run` are clean with the pinned version, and `go mod tidy -diff` shows nothing
- [ ] Tests added or updated, with 100% unit test coverage and `-race`. A bug fix has a regression test. The suite passes.
- [ ] Every goroutine started can be stopped, and its error is handled
- [ ] No printing in app code, and no secrets or personal data in logs or errors
- [ ] Outbound calls and servers have timeouts, and callers get a generic error message
- [ ] New environment variables are in `.env.example` and the deploy config, and new secrets are in the secret manager
- [ ] `govulncheck` is clean, and `go.mod` and `go.sum` changes are reviewed
- [ ] Docs and changelog updated
- [ ] Independent pre-push review by a reviewer subagent is clean and recorded in the PR

## References: read when needed

- `references/project-setup.md`: when **creating a new project**, choosing a layout, or adding a Makefile, linter or Dockerfile
- `references/errors-logging-config.md`: when writing **error handling, logging, configuration, secrets, HTTP clients or servers**
- `references/concurrency.md`: when writing, reviewing or debugging **goroutines, channels, locks or shutdown**
- `references/testing.md`: when **writing or restructuring tests, or finding a flaky one**, integration-test gating or coverage
- `references/security-and-dependencies.md`: when **adding or upgrading dependencies**, handling untrusted input, or touching CI security checks
- `references/sources.md`: where each rule comes from
- `assets/golangci.yml`, `assets/Makefile`, `assets/Dockerfile`: starting templates for new projects
