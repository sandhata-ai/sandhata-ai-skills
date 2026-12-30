# Sources

Written in December 2026. All the text here is original. No published skill was copied.

## Sandhata
`sandhata-python` supplied the structure and the rules that don't depend on the language: rule zero, errors and log hygiene, timeouts, configuration and secrets, money, 100% coverage, opt-in integration tests, CI security checks, pre-push review. **Keep the shared rules in step:** if one changes there, change it here, in `sandhata-rust` and in `sandhata-typescript`.

## Published Go skills consulted

| Skill | Licence | Influence |
|---|---|---|
| samber/cc-skills-golang (`error-handling`, `concurrency`, `safety`, `security`, `testing`, `lint`) | MIT | Handling an error once, goroutine ownership, nil and slice traps |
| JetBrains/go-modern-guidelines (`use-modern-go`) | Apache-2.0 | Matching idioms to the version in `go.mod` |
| affaan-m/everything-claude-code (`golang-patterns`, `golang-testing`) | MIT | Table-driven tests, small interfaces |
| wshobson/agents (`go-concurrency-patterns`) | MIT | Choosing between channels, locks and errgroup |

**Where we differ:** coverage is 100% (some suggest 80%), integration tests use an environment variable rather than a build tag, and we use the standard library for errors and logging rather than a third-party package.

For a tool that lists the idioms for one Go version, JetBrains' skill can be piloted alongside this one, pinned like any third-party skill (see `docs/model-policy.md`). It downloads and runs a program on first use, so review it first.

## Documentation
Effective Go, Go Code Review Comments, the Go release notes (1.21 to 1.27), the Go security best practices and govulncheck pages (go.dev), Uber's Go style guide (Apache-2.0), and the golangci-lint documentation.

## Updating this skill
Go releases every February and August. After each one, update rule 4, the pins in `assets/` and the oldest supported version, then bump `metadata.version` and record it in the repo `CHANGELOG.md`.
