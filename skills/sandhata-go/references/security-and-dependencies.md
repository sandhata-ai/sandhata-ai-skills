# Security and dependencies

## Adding or upgrading a dependency
1. Ask whether the standard library can do it. It covers HTTP routing, JSON, logging, crypto, templates and testing. "A little copying is better than a little dependency."
2. Check the module's maintenance, licence (no copyleft in distributed code without approval) and importers on pkg.go.dev. Check the path letter by letter: typosquats are common.
3. `go get <module>@<version>`, then `go mod tidy`. Never edit `go.sum`.
4. **Review the `go.mod` and `go.sum` diffs like code.** Go picks the lowest version that satisfies every requirement, so one new module can raise others. `go mod why -m <module>` tells you who needs it.
5. Take a release that's at least a few days old, unless it fixes a vulnerability that affects you.
6. Let Dependabot or Renovate (`gomod`) open the update PRs. Merge them once CI passes and the changelog has been read.
7. A `replace` line carries a comment with its reason. Never commit one that points to a local path.

Never turn off `GOSUMDB` or `GOFLAGS=-mod=readonly` globally to get past an error. For private modules set `GOPRIVATE`, which also stops their names from being sent to the public proxy.

## CI security checks (expected in every Go repo)

| Check | Tool | Policy |
|---|---|---|
| Secret scan | repo script, gitleaks or detect-secrets | Runs as a pre-commit hook **and** in CI |
| SAST | Semgrep `p/default`, plus gosec through golangci-lint | Fails on **new** findings. Suppress with `//nolint:gosec // <reason>` or `// nosemgrep: <rule-id>` plus a reason |
| Vulnerabilities | `govulncheck ./...` | Fails if the code **calls** a vulnerable function |
| Module integrity | `go mod verify`, `go mod tidy -diff` | Fails on any difference |
| Image scan | Trivy (`sandhata-docker-build`) | Fails on critical vulnerabilities that have a fix |
| Weekly rescan | scheduled workflow | Re-runs the audits, because new advisories appear for code nobody has changed |

Pin the versions of these tools in CI, and pin third-party GitHub Actions by commit SHA.

- govulncheck also reports vulnerabilities in the standard library. Those are fixed by upgrading Go itself, in `go.mod` and in the build image.
- It has no ignore list. If an advisory can't be fixed yet, record who accepted it and until when. CI then has to read the `-json` output and fail on every **called** vulnerability that isn't on that list. With `-json` the exit code is 0 whatever it finds, so without that step the check is off.

## If a secret leaks
Removing it from the file isn't enough. **Rotate it**, then tell the repo owner, and follow the security incident process.

## Code-level rules
- **Commands:** `exec.CommandContext(ctx, "git", "log", "--", path)` with separate arguments. Never `sh -c` with input. A value that starts with `-` can still be read as a flag, so put `--` before it.
- **Files:** open paths that come from outside through `os.OpenRoot` (Go 1.24), which blocks `..` and symlink escapes. `filepath.Join` and `filepath.Clean` don't.
- **Archives and uploads:** limit the total size and the number of entries while unpacking.
- **Random values:** `crypto/rand` (`rand.Text()` from Go 1.24) for tokens, never `math/rand`. Compare secrets with `subtle.ConstantTimeCompare`.
- **TLS:** never set `InsecureSkipVerify`, tests included. Give the test client the test server's CA (`srv.Client()`).
- **HTML:** `html/template`, never `text/template`. Don't convert input to `template.HTML`.
- **JSON input:** `json.Decoder` ignores unknown fields unless you call `DisallowUnknownFields`, and matches field names without regard to case. `encoding/json/v2` (Go 1.27) matches case exactly, but still ignores unknown fields unless you pass `json.RejectUnknownMembers(true)`. Validate values after decoding, because a missing field is just a zero value. Use a pointer where "missing" and "zero" mean different things.
- **URLs from users:** allow-list the hosts, and check the address in the dialer's `Control` hook so that DNS or a redirect can't lead to an internal address.
- **Integers:** check the range before `int32(x)` or `uint(x)`. Conversion wraps silently.
- **Slices:** `append` can write into the caller's array. Use `slices.Clone` before keeping or changing a slice you were given.
- **Security invariants documented beside the code are never weakened to make a test pass.** If one seems wrong, raise it with the owner.
