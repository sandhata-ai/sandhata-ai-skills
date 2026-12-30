# Sources

Written in December 2026. All the text here is original. No published skill was copied.

## Sandhata
`sandhata-python` supplied the structure and the rules that don't depend on the language: rule zero, errors and log hygiene, timeouts, configuration and secrets, money, 100% coverage, opt-in integration tests, CI security checks, pre-push review. **Keep the shared rules in step:** if one changes there, change it here, in `sandhata-go` and in `sandhata-typescript`.

## Published Rust skills consulted

| Skill | Licence | Influence |
|---|---|---|
| apollographql/skills (`rust-best-practices`) | MIT | Borrowing before cloning, thiserror and anyhow, `#[expect]` with a reason |
| leonardomso/rust-skills | MIT | Coverage of topics: ownership, async, unsafe, API design |
| trailofbits/skills (`rust-review`) | CC BY-SA 4.0 | Which kinds of bug safe Rust doesn't prevent. No text was reused |
| affaan-m/everything-claude-code (`rust-patterns`, `rust-testing`) | MIT | Exhaustive matching, newtypes, `cargo llvm-cov` |
| wshobson/agents (`rust-async-patterns`) | MIT | Task ownership and shutdown |

**Where we differ:** coverage is 100% of lines, `unsafe` is forbidden by default rather than discouraged, and comments don't carry issue numbers.

For a deep security audit of a Rust codebase, Trail of Bits' `rust-review` can be piloted, pinned like any third-party skill (see `docs/model-policy.md`).

## Documentation
The Rust Book, Rust API Guidelines, Rust 2024 Edition Guide, Rustonomicon, Clippy lint list, Cargo Book, and the Tokio, tracing, reqwest, cargo-deny and cargo-llvm-cov documentation.

## Updating this skill
Rust releases every six weeks. Check the pins in `assets/` every quarter, run the templates against a sample crate, then bump `metadata.version` and record it in the repo `CHANGELOG.md`.
