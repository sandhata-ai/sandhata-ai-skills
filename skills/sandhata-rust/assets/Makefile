# Sandhata starting Makefile for a Rust project. CI runs these same targets.
# Pinned tools. Upgrading one is its own PR.
LLVM_COV_VERSION := 0.9.4
DENY_VERSION := 0.22.3

.PHONY: tools format lint test coverage test-integration audit

tools:
	cargo install --locked cargo-llvm-cov@$(LLVM_COV_VERSION) cargo-deny@$(DENY_VERSION)

format:
	cargo fmt --all

lint:
	cargo fmt --all --check
	cargo clippy --workspace --all-targets --all-features --locked -- -D warnings
	RUSTDOCFLAGS="-D warnings" cargo doc --workspace --all-features --no-deps --locked

test:
	cargo test --workspace --all-features --locked

# Counts lines, not a percentage: 99.96% would round up to 100. lcov.info is for the
# changed-lines gate in sandhata-code-review.
NOT_COUNTED := --ignore-filename-regex '(^|/)src/main\.rs$$'

coverage:
	cargo llvm-cov --workspace --all-features --locked \
		$(NOT_COUNTED) --show-missing-lines --fail-uncovered-lines 0
	cargo llvm-cov report $(NOT_COUNTED) --lcov --output-path lcov.info

test-integration:
	@# Fails when none passed: a run without any tests would otherwise look green.
	@log=$$(mktemp); \
	APP_INTEGRATION=1 cargo test --workspace --all-features --locked --tests -- --ignored > $$log 2>&1; \
	status=$$?; cat $$log; \
	grep -qE '^test result: ok\. [1-9]' $$log || { echo "no integration test passed"; status=1; }; \
	rm -f $$log; exit $$status

audit:
	cargo deny --locked check
