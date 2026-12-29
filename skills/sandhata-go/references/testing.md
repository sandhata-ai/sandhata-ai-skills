# Testing standard

## Layout
- Unit tests sit next to the code, in `<file>_test.go`. Test through the public API (`package billing_test`) by default, and use the internal package only for what can't be reached that way.
- Integration tests sit in `<name>_integration_test.go`. Their names start with `TestIntegration`, which is what `make test-integration` selects.
- Fixtures go in `testdata/`, which Go ignores when building.

## Unit tests

```go
func TestRefund(t *testing.T) {
	t.Parallel()
	tests := map[string]struct {
		charged, refund int64
		wantErr         error
	}{
		"within the charge":     {charged: 500, refund: 200},
		"over the charge fails": {charged: 500, refund: 501, wantErr: billing.ErrRefundTooLarge},
	}
	for name, tc := range tests {
		t.Run(name, func(t *testing.T) {
			t.Parallel()
			err := billing.CheckRefund(tc.charged, tc.refund)
			if !errors.Is(err, tc.wantErr) {
				t.Errorf("CheckRefund(%d, %d) = %v, want %v", tc.charged, tc.refund, err, tc.wantErr)
			}
		})
	}
}
```

- **No network, no database, no real clock.** `httptest.NewServer` on localhost is fine. Inject a `now func() time.Time`, or use `testing/synctest`.
- **Name cases after behaviour.** A failure message says what was called, what came back and what was wanted.
- Use `t.Fatal` when the test can't go on, `t.Error` otherwise. Never call `t.Fatal` from another goroutine.
- Helpers call `t.Helper()` and clean up with `t.Cleanup`. Use `t.TempDir()`, `t.Setenv()` and `t.Context()`. `t.Setenv` doesn't work in a parallel test.
- Prefer a small hand-written fake to a generated mock. Assert on results, not on which calls were made.
- Never `time.Sleep` to wait for something. Wait on a channel, or poll with a deadline.

## Integration tests

Run against the **real dependency**, such as a migrated throwaway Postgres. **Opt in with an environment variable**, so that a plain `go test ./...` stays fast and offline:

```go
func TestIntegrationStoreRoundTrip(t *testing.T) {
	if os.Getenv("APP_INTEGRATION") != "1" {
		t.Skip("integration tests need APP_INTEGRATION=1")
	}
	// …
}
```

Prefer this to a build tag: tagged files aren't compiled or linted by default, so they break unnoticed. Follow the repo if it already uses tags. **Create keys and secrets inside the test,** and clean up every row and file. A skipped test hasn't passed, so `make test-integration` fails unless at least one integration test passed. It can't notice a misnamed one when others pass, so check the name in review.

## Fuzzing
Write a `FuzzXxx` test for anything that parses untrusted input. Its seed cases run in every `go test`. Run it for longer in a scheduled job, and commit any failing input it finds to `testdata/fuzz/`.

## Coverage

**The Sandhata standard is 100% unit test coverage**, on the changed lines and for the total. `make coverage` checks the total:
- `-coverpkg` lists every package outside `cmd/`, so a package with no tests counts too. Without it, an untested package can go missing from the total.
- Leave out only `cmd/`, which holds a thin `main`. Go has no "ignore this line" marker, so if a line can't be tested, change the design: usually by injecting the dependency that fails.
- An untested `if err != nil` is the usual gap. Test it with a fake that returns an error, because that's the path that breaks in production.

For the changed lines, convert the profile for the `sandhata-code-review` coverage gate:

```bash
go run github.com/jandelgado/gcov2lcov@v1.1.1 -infile coverage.out -outfile lcov.info
python3 <skills>/sandhata-code-review/scripts/coverage_gate.py --report lcov.info --base origin/main
```

This gate reports a changed file as "not in the coverage report" when it's in `cmd/`, or contains no functions. Those are the two accepted exceptions. Name the file in the PR, and check that `main` really is thin.

- Every covered line needs an assertion on its behaviour. Running it isn't testing it.
- Changes to auth or multi-tenant scoping include a test that **another tenant's user can't reach the data**.

## Regression and flakiness
- A bug fix includes a test that **fails on the old code**. Say so in the PR.
- Look for flakiness with `go test -race -count=20 -shuffle=on ./...`. Fix a flaky test, don't retry it.
- Go caches passing results. Use `-count=1` when the outcome depends on something outside the code.
