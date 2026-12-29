---
name: sandhata-rust
description: >-
  Sandhata's Rust engineering standard: how to write, debug, test, lint, secure
  and ship Rust code (services, libraries, CLIs) the Sandhata way. Use when
  working on, or answering any question about, Rust code (.rs files,
  Cargo.toml), even if the user doesn't mention Rust. Load it before answering,
  also for a quick question. Covers writing or changing code; finding bugs, failing or flaky
  tests, panics and hangs; borrow-checker and lifetime errors; the best way to
  write or structure something, or to run work concurrently with a limit;
  choosing or adding a crate; setting up a new crate or workspace, clippy,
  rustfmt or cargo-deny; async, Tokio and unsafe code; errors, logging,
  configuration and secrets; and reviewing Rust changes (for a PR or diff, use
  sandhata-code-review as well). Not for the Docker build pipeline (use
  sandhata-docker-build) or for other languages in the same repository.
metadata:
  owner: ai-practice
  version: 0.1.1
  status: draft
  model-tier: adaptive
  adoption: optional
---

# Sandhata Rust standard

This applies the rules of `sandhata-python` to Rust, together with established Rust practice. `references/sources.md` lists what came from where.

## Model

This skill's tier is **adaptive** (`docs/model-policy.md` in the skills repo):
- **Advanced model** (Claude Opus or Fable, or the organisation's most capable OpenAI model) for designing or planning a change, anything touching auth, tenancy, secrets, money, migrations or concurrency, **any `unsafe` or FFI**, public API design, debugging failures that aren't obvious, and multi-crate refactors.
- **Standard model** (Claude Sonnet or equivalent) for well-specified changes with a clear plan: implementing a defined behaviour, writing its tests, docs, config and dependency bumps.
- If a routine task turns out to touch one of the advanced areas, stop and say so. Hand it to an advanced-model agent (`sandhata-planner` to re-plan) if your tool allows, or ask the user to switch models.

## Rule zero: the repository wins

Before you write anything, **read the repo's own rules and follow them where they differ from this skill**. Look for:

- `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md` and the README of the crate you're touching
- `Cargo.toml` (`edition`, `rust-version`, `[lints]`, features, workspace dependencies), `rust-toolchain.toml`
- `rustfmt.toml`, `clippy.toml`, `deny.toml`, `.cargo/config.toml`, `Makefile` or `justfile`, CI workflows

Run the repo's own commands (`make lint test`, …) rather than inventing new ones. This skill covers what a repo leaves unsaid, and it's the default for new projects.

## Core rules

**Toolchain**
1. **Format with `cargo fmt`** and its default settings.
2. **Lint with `cargo clippy --all-targets --locked -- -D warnings`.** Lint levels live in `Cargo.toml` (`[lints]`), so everyone gets the same ones. New projects start from `assets/Cargo.toml`. Widening lints in an existing repo is a separate change that fixes the existing findings.
3. **Pin the toolchain** in `rust-toolchain.toml` for services, the same version as the build image. A new release adds lints, so upgrading is its own PR. Use stable; nightly only for tools such as Miri. New crates use the 2024 edition. A library declares the oldest version it's tested on in `rust-version`.

**Code**
4. **Make wrong states impossible to write.** Use enums rather than flags and strings, and newtypes for IDs and amounts (`TenantId`, not `String`). Parse input into those types at the boundary. Match your own enums without a `_` arm, so a new variant is a compile error.
5. **Borrow in parameters, own in structs.** Take `&str`, `&[T]` and `&Path`. When the borrow checker objects, rethink who owns the data first. Don't scatter `.clone()`, `Rc<RefCell<…>>` or `'static` to silence it. A clone that's cheap and clear is fine.
6. **Document every public item,** with `# Errors` and `# Panics` sections where they apply. Elsewhere, comment only when the code can't explain itself. **No issue or PR numbers in code comments.**
7. **No `unwrap()`, `panic!`, `todo!` or unchecked indexing in production code.** Return a `Result` and use `?`. `expect` is allowed for something that can't happen, with a message that says why. Tests may unwrap.
8. **Make errors typed and safe.** Libraries, and any code whose callers branch on the failure, use an enum with `thiserror`. Applications may use `anyhow` with `.context(…)` at the top level. Never swallow an error with `let _ =` or `.ok()` without a comment that says why, and never on a security or audit path.
9. **Give callers a generic message in the app's normal error shape,** and send the detail to the log. Never return an error's `Display` or `Debug` text to an API caller or a model.
10. **Log with `tracing`, don't print.** Include the request or call ID as a span field. **Never log secrets, tokens, or personal or client data** at INFO or above. Hold secrets in a type whose `Debug` output is redacted, such as `secrecy::SecretString`: a derived `Debug` prints everything.
11. **Every outbound call has a timeout.** `reqwest`'s async client has none by default. Don't follow redirects on requests that carry credentials.
12. **Configuration comes from the environment,** read once at startup into a typed struct, with a safe local default in `.env.example`. **Secrets come from the environment or a secret manager, never from flags, code or committed files.** A service that lacks a required variable refuses to start.
13. **Represent money as `i64` minor units** (pence or cents) or `rust_decimal::Decimal`, never as a float. Use `checked_add` and friends on amounts, sizes and anything from outside, and `try_from` instead of `as` to narrow. Release builds wrap on overflow unless `overflow-checks = true`, which our template sets.

**Unsafe** (details in `references/unsafe-and-async.md`)
14. **`unsafe` is forbidden by default,** through `unsafe_code = "forbid"`. A crate that truly needs it isolates it in one small module, with a `// SAFETY:` comment on every block, tests under Miri, and an advanced-model review.

**Async** (details in `references/unsafe-and-async.md`)
15. **Use async for waiting on I/O, not by default.** Never block the runtime: move blocking or CPU-heavy work to `spawn_blocking`. Never hold a `std` lock across `.await`.
16. **Every task has an owner, a way to stop and somewhere for its error to go.** Channels are bounded. Treat every `.await` as a point where the future may be dropped.

**Tests** (details in `references/testing.md`)
17. **Use the built-in test harness.** Unit tests sit in the module, and tests of the public API in `tests/`.
18. **Unit tests never touch the network or a real database. Integration tests** run against the real dependency, and are skipped unless an opt-in environment variable is set. A mock of the system you integrate with isn't enough on its own.
19. **Unit test coverage is 100% of lines**, both changed and total, measured with `cargo llvm-cov`. A bug fix comes with a test that fails without it.
20. **Tests generate their own keys and secrets.** Never use real credentials, even in fixtures.

**Dependencies and supply chain** (details in `references/security-and-dependencies.md`)
21. **Commit `Cargo.lock`,** for libraries too, and build with `--locked` in CI. Review its diff like code. Every crate can run code on your machine at build time.
22. **Keep dependencies few.** Turn off default features you don't use. Put optional integrations behind features.
23. **CI runs a secret scan, SAST (Semgrep) and `cargo deny check`.** A suppression (`#[expect(clippy::…, reason = "…")]`, an ignored advisory) carries its reason.
24. **Never weaken a security check or invariant to make a test pass.**

## Workflow

1. **Orient.** Apply rule zero: read the repo rules, find the lint and test commands, and note the edition and Rust version.
2. **Plan the change, including its tests.** Start with the types and signatures. For a bug, write the failing test first.
3. **Implement**, following the core rules. Run `cargo check` often. Read the whole compiler message: it usually names the fix. Make side effects (I/O, network, time) injectable so they can be tested.
4. **Format, lint and test** with the repo's own commands, for example:
   ```bash
   make format lint test
   ```
5. **Update the docs in the same change.** That covers the README or ARCHITECTURE when behaviour, endpoints, configuration or structure change, `.env.example` for new variables, and the CHANGELOG where the repo keeps one.
6. **Self-review** against the definition of done below.
7. **Independent review before push.** Follow the `sandhata-review-before-push` skill: a reviewer subagent on a different (preferably advanced) model reviews your diff. Fix every BLOCKER and MAJOR, repeat until clean, then commit and push with the review recorded in the PR.

## Definition of done (Rust change)

- [ ] Follows the repo's own rules, and this skill where the repo is silent
- [ ] `cargo fmt --check` and `cargo clippy … -D warnings` are clean with the pinned toolchain, for every feature set you ship
- [ ] Tests added or updated, with 100% line coverage. A bug fix has a regression test. The suite and the doc tests pass.
- [ ] No `unwrap`, `panic!` or unexplained `expect` in production code. No new `unsafe`, or it has `SAFETY` comments, Miri and an advanced-model review
- [ ] No printing in app code, and no secrets or personal data in logs, errors or `Debug` output
- [ ] Outbound calls have timeouts, and callers get a generic error message
- [ ] New environment variables are in `.env.example` and the deploy config, and new secrets are in the secret manager
- [ ] `cargo deny check` is clean, and the `Cargo.lock` change is reviewed
- [ ] A library's public API change follows semver
- [ ] Docs and changelog updated
- [ ] Independent pre-push review by a reviewer subagent is clean and recorded in the PR

## References: read when needed

- `references/project-setup.md`: when **creating a new crate or workspace**, or adding lints, a Makefile or a Dockerfile
- `references/errors-logging-config.md`: when writing **error handling, logging, configuration, secrets or HTTP clients**
- `references/unsafe-and-async.md`: when writing, reviewing or debugging **async code, tasks, locks, shutdown, `unsafe` or FFI**
- `references/testing.md`: when **writing or restructuring tests, or finding a flaky one**, integration-test gating or coverage
- `references/security-and-dependencies.md`: when **adding or upgrading crates**, handling untrusted input, or touching CI security checks
- `references/sources.md`: where each rule comes from
- `assets/Cargo.toml`, `assets/clippy.toml`, `assets/deny.toml`, `assets/rust-toolchain.toml`, `assets/Makefile`, `assets/Dockerfile`: starting templates for new projects
