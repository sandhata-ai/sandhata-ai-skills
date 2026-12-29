# Security and dependencies

## Adding or upgrading a crate
1. Ask whether `std` or a crate you already have can do it. `cargo tree` shows what a new one brings with it.
2. Check its maintenance, licence and downloads. Check the name letter by letter: typosquats are common. A `build.rs` or procedural macro runs **on your machine** when you compile, so read it for a little-known crate.
3. `cargo add <crate> --no-default-features --features <what you need>`.
4. **Review the `Cargo.lock` diff like code.** `cargo tree -i <crate>` tells you who needs a crate, and `cargo tree -d` lists duplicates.
5. Take a release that's at least a few days old, unless it fixes a vulnerability that affects you.
6. Update on purpose: `cargo update -p <crate>`. A plain `cargo update` changes everything at once.
7. Let Dependabot or Renovate (`cargo`) open the update PRs. Merge them once CI passes and the changelog has been read.
8. `[patch]` entries and git dependencies pin a `rev` and carry a comment with their reason.

Use `--locked` in CI and in the Dockerfile. Without it, Cargo may quietly change the lockfile.

## CI security checks (expected in every Rust repo)

| Check | Tool | Policy |
|---|---|---|
| Secret scan | repo script, gitleaks or detect-secrets | Runs as a pre-commit hook **and** in CI |
| SAST | Semgrep `p/default`, plus clippy | Fails on **new** findings. Suppress with `// nosemgrep: <rule-id>` or `#[expect(clippy::…, reason = "…")]` |
| Vulnerabilities, licences, sources | `cargo deny check` | Fails on advisories, yanked crates, licences not on the list, and crates from outside crates.io |
| Unsafe code | `unsafe_code = "forbid"` | Fails. Crates with an exception run Miri |
| Image scan | Trivy (`sandhata-docker-build`) | Fails on critical vulnerabilities that have a fix |
| Weekly rescan | scheduled workflow | Re-runs the audits, because new advisories appear for code nobody has changed |

Pin the versions of these tools in CI, and pin third-party GitHub Actions by commit SHA.

- An advisory that can't be fixed yet goes in `deny.toml` under `ignore`, with a `reason` that names the owner and the date to look at it again.
- Trivy can't see the crates inside a normal Rust binary, so the image scan covers only the base image. `cargo deny` is what covers your dependencies. `cargo auditable build` embeds the list in the binary if you want both.

## If a secret leaks
Removing it from the file isn't enough. **Rotate it**, then tell the repo owner, and follow the security incident process.

## Code-level rules
The compiler prevents memory errors in safe code. It doesn't prevent these:

- **Panics from input.** Indexing, slicing a `&str` inside a character, division by zero, `unwrap` and unbounded recursion all let a caller crash a request. Use `get`, `checked_div` and depth limits.
- **Integer overflow and `as`.** `as` cuts values off silently. Use `try_from` and the `checked_…` methods.
- **Allocation from input.** `Vec::with_capacity(n)` with `n` from outside can end the process. Check it against a limit first.
- **Paths.** `base.join(input)` **replaces** `base` when `input` is absolute, and `..` escapes it. Accept a plain file name, or use `cap-std`.
- **Commands.** `Command::new("git").args([…])` with separate arguments. Never `sh -c` with input. A value that starts with `-` can still be read as a flag, so put `--` before it.
- **SQL.** Bound parameters only.
- **Deserialising.** Use `#[serde(deny_unknown_fields)]` on configuration and on requests you define. Validate with `#[serde(try_from = "…")]`, so an invalid value can't exist. A type whose constructor enforces a rule never derives `Deserialize` without it.
- **Secrets.** Generate tokens with `getrandom` or `rand`'s OS generator. Compare them with `subtle::ConstantTimeEq`, never `==`. Don't write your own cryptography.
- **TLS.** Never call `danger_accept_invalid_certs`, tests included. Add the test server's CA to the test client.
- **URLs from users.** Allow-list the hosts, and check the resolved address, so that DNS or a redirect can't lead to an internal one.
- **Security invariants documented beside the code are never weakened to make a test pass.** If one seems wrong, raise it with the owner.
