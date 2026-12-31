# Project setup

## Choose the shape

| Kind | Layout |
|---|---|
| **Service or CLI** | `src/main.rs` (a few lines) and `src/lib.rs` with everything else, in one package |
| **Library** | `src/lib.rs`. Export the public API there and keep modules private |
| **Several crates** | A workspace with `crates/<name>/`, shared versions in `[workspace.dependencies]` and shared lints in `[workspace.lints]` |

Group modules by domain (`billing`, `tenant`), not by kind (`models`, `utils`). Default to private, then `pub(crate)`, then `pub`. Start with one crate, and split when a part is released separately or compile time demands it.

## Keep `main` thin

Tests can't call `main`, so it only connects the process to a library function that they can:

```rust
fn main() -> std::process::ExitCode {
    app::run(|name| std::env::var(name).ok(), &mut std::io::stderr())
}
```

`run` lives in `lib.rs`. It reads the configuration through the function it's given, reports errors and returns the exit code. `src/main.rs` is the only file left out of the coverage total.

## New project: steps

```bash
cargo new --lib my-service
```

1. Merge `assets/Cargo.toml` into yours, and copy `clippy.toml`, `deny.toml`, `rust-toolchain.toml` and `Makefile` next to it.
2. In a workspace, move `[lints]` to `[workspace.lints]` and put `lints.workspace = true` in **every** crate. A crate without that line has no lints.
3. A library removes `rust-toolchain.toml` if it has to test several versions, and sets `rust-version` to the oldest. CI builds with that version.
4. Add `.env.example` with a safe local default for every variable.
5. For a container, start from `assets/Dockerfile` and use the pipeline in `sandhata-docker-build`.
6. For CI, use the template in `sandhata-ci-efficiency` and replace its Python steps with `make lint coverage audit` and `cargo test --doc --workspace --all-features --locked`. `coverage` already runs the other tests, so CI doesn't need `test` as well. Cache `~/.cargo/registry` and `target/`, keyed on `Cargo.lock` and the toolchain: Rust builds are slow enough for this to matter.
7. If it serves an HTTP API, generate and commit its `openapi.json`, and check it in CI: `openapi-setup.md` in `sandhata-api-design` has the steps.

## Makefile targets

Use the same names as other Sandhata repos, so people, CI and AI agents all run the same thing:

| Target | Does |
|---|---|
| `make format` | `cargo fmt` |
| `make lint` | Format check, clippy and docs with warnings as errors: exactly what CI runs |
| `make test` | Unit tests, API tests and doc tests |
| `make coverage` | Tests, fails below 100% of lines, and writes `lcov.info` |
| `make test-integration` | Integration tests, with the opt-in variable set. Fails if none passed |
| `make audit` | `cargo deny check` |

`make tools` installs `cargo-llvm-cov` and `cargo-deny` at the pinned versions. That compiles them, so CI should download the released binaries at the same versions, or cache them.

## Features
- Features only **add** things. Cargo turns on every feature that any crate in the build asks for, so a feature that removes or replaces behaviour breaks someone.
- Test the default set, `--all-features` and `--no-default-features` if you ship more than one.

## Container

`assets/Dockerfile` builds in the Rust image and copies one binary into a distroless image with no shell, running as uid 65532.
- The build image and the runtime image use the same Debian release. A binary linked against a newer glibc won't start on an older one.
- Crates that link to C libraries, such as OpenSSL, need them in both images. Prefer the `rustls` feature.
- The image has no Python to run a smoke test with, so give the binary a `--version` flag and use that as the smoke test in `sandhata-docker-build`.

## Git hygiene

- Ignore `target/`, `.env`, keys and `*.pem`. **Commit `Cargo.lock`.**
