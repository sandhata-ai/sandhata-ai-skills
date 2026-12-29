# Sandhata starting Makefile for a Go project. CI runs these same targets.
# Pinned tools. Upgrading one is its own PR.
GOLANGCI := go run github.com/golangci/golangci-lint/v2/cmd/golangci-lint@v2.16.0
GOVULNCHECK := go run golang.org/x/vuln/cmd/govulncheck@v1.11.0

# What counts towards coverage: everything except cmd/, which holds a thin main.
# Only the cmd/ at the module root: internal/cmd counts.
COVERPKG = $(shell go list -f '{{.ImportPath}} {{.Module.Path}}' ./... \
	| awk 'index($$1 "/", $$2 "/cmd/") != 1 { print $$1 }' | paste -sd, -)

.PHONY: format lint test coverage test-integration audit

format:
	$(GOLANGCI) fmt

lint:
	$(GOLANGCI) fmt --diff
	$(GOLANGCI) run
	go mod tidy -diff

test:
	go test -race -shuffle=on ./...

coverage:
	go test -race -shuffle=on -coverpkg=$(COVERPKG) -coverprofile=coverage.out ./...
	@go tool cover -func=coverage.out | tail -1
	@# Check blocks, not the percentage: 99.96% prints as 100.0%. With -coverpkg a
	@# block is listed once per test package, and counts as covered if any ran it.
	@awk 'NR > 1 && $$2 > 0 { n++; hits[$$1] += $$3 } \
		END { if (!n) { print "nothing was measured"; exit 1 } \
		for (b in hits) if (!hits[b]) { print "not covered: " b; bad = 1 } exit bad }' coverage.out

test-integration:
	@# Fails when none passed: skipped or misnamed tests would otherwise look green.
	@log=$$(mktemp); \
	APP_INTEGRATION=1 go test -race -count=1 -v -run '^TestIntegration' ./... > $$log 2>&1; \
	status=$$?; cat $$log; \
	grep -q '^--- PASS: TestIntegration' $$log || { echo "no integration test passed"; status=1; }; \
	rm -f $$log; exit $$status

audit:
	go mod verify
	$(GOVULNCHECK) ./...
