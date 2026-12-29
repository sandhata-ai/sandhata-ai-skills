# Testing standard

## Layout

| Kind | Where |
|---|---|
| Unit tests | `#[cfg(test)] mod tests` at the bottom of the file |
| Public API tests | `tests/<area>.rs`. Each file compiles as its own crate, so keep them few, and put shared helpers in `tests/common/mod.rs` |
| Integration tests against real systems | `tests/integration.rs`, opt-in |
| Examples in docs | `///` code blocks, which `cargo test` runs |

Code in `tests/` can run a binary (`env!("CARGO_BIN_EXE_app")`), but can't call its functions. That's one more reason to keep the logic in `lib.rs`.

## Unit tests

```rust
#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn refund_over_the_charge_is_rejected() {
        let cases = [(500, 501), (0, 1)];
        for (charged, refund) in cases {
            assert_eq!(
                check_refund(charged, refund),
                Err(RefundError::TooLarge),
                "charged {charged}, refund {refund}"
            );
        }
    }
}
```

- **No network, no database, no real clock.** Pass the time in, or use `#[tokio::test(start_paused = true)]`, which needs Tokio's `test-util` feature.
- **Name tests after behaviour.** Give each table row a message, so a failure says which one it was. Use `rstest` if the repo already does.
- Assert on the error **variant**, not on its text or only on `is_err()`.
- Prefer a small hand-written fake behind a trait to a generated mock.
- `#[should_panic]` always has `expected = "…"`. Without it, any panic passes.
- Tests in one binary share a process and run in parallel. Don't rely on global state, the working directory or environment variables. Use `tempfile` for files.

## Integration tests

Run against the **real dependency**, such as a migrated throwaway Postgres. **Opt in with an environment variable**, so that a plain `cargo test` stays fast and offline:

```rust
#[test]
#[ignore = "needs APP_INTEGRATION=1 and a database"]
fn store_round_trip() {
    assert_eq!(std::env::var("APP_INTEGRATION").as_deref(), Ok("1"));
    // …
}
```

Rust has no way to skip a test while it runs, and an early `return` would report a pass. `#[ignore]` reports it honestly, and `make test-integration` sets the variable and runs only the ignored tests. It fails unless at least one passed. **Create keys and secrets inside the test,** and clean up every row and file.

## Property tests and fuzzing
- Use `proptest` for rules that hold for all input: a round trip, an ordering, "never panics". Commit its `proptest-regressions/` files.
- Use `cargo fuzz` for parsers of untrusted input, in a scheduled job. It needs nightly.

## Coverage

**The Sandhata standard is 100% unit test coverage of lines**, both changed and total. `make coverage` checks the total. Leave out only `src/main.rs`.

- cargo-llvm-cov also skips `tests`, `examples` and `benches` folders, and files named `tests.rs` or `…_tests.rs`, even inside `src/`. Never put production code under those names.
- Stable Rust has no "ignore this" marker, so if a line can't be tested, change the design: usually by passing in the dependency that fails.
- `?` hides an untested error path, because the line counts as covered when the call succeeds. Look at the uncovered **regions** in `cargo llvm-cov --html`, and test the failures that matter.
- The summary table can show missed lines although the check passes. It counts every compiled copy of a generic function, while the check counts a line as covered if any copy ran it. Trust the "Uncovered Lines" list.
- Tests inside `src/` files count towards the total too. That's harmless at 100%.

For the changed lines, use the `sandhata-code-review` coverage gate:

```bash
make coverage   # also writes lcov.info
python3 <skills>/sandhata-code-review/scripts/coverage_gate.py --report lcov.info --base origin/main
```

This gate reports a changed file as "not in the coverage report" when it's `src/main.rs`, or contains no functions. Those are the two accepted exceptions. Name the file in the PR, and check that `main` really is thin.

- Every covered line needs an assertion on its behaviour. Running it isn't testing it.
- Changes to auth or multi-tenant scoping include a test that **another tenant's user can't reach the data**.

## Regression and flakiness
- A bug fix includes a test that **fails on the old code**. Say so in the PR.
- Never `sleep` to wait for something. Use a channel or `Notify`, with a timeout.
- `cargo-nextest` runs each test in its own process, which is faster on large suites. It doesn't run doc tests, so also run `cargo test --doc`.
