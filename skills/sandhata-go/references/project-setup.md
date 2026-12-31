# Project setup

## Choose the shape

| Kind | Layout |
|---|---|
| **Service** | `cmd/<app>/main.go` (a few lines), everything else under `internal/<domain>/` |
| **Library** | Package at the module root, details in `internal/`. No `pkg/` folder |
| **CLI** | As a service. Use the standard `flag` package until you need subcommands |

Group by domain (`internal/billing`, `internal/tenant`), not by technical layer (`models`, `controllers`). Start with few packages and split when one has two reasons to change. An import cycle means the boundary is in the wrong place.

In a monorepo, prefer one module. Use several only when parts are released separately. Commit `go.work` only if the team agrees to.

## Keep `main` thin

`main` can't be unit tested, so it only connects the process to a `run` function that can:

```go
func main() {
	if err := app.Run(context.Background(), os.Getenv, os.Stderr); err != nil {
		fmt.Fprintln(os.Stderr, "fatal:", err)
		os.Exit(1)
	}
}
```

`Run` lives in `internal/app`. It reads the configuration through the `getenv` function it's given, builds the dependencies, starts the server and blocks until shutdown. `cmd/` is the only code left out of the coverage total.

## New project: steps

```bash
go mod init <module path>
cp <skill>/assets/golangci.yml .golangci.yml
cp <skill>/assets/Makefile Makefile
```

1. Set the `go` line to the version you build with. For a library, set the oldest version you test on.
2. Add `cmd/`, `internal/` and tests next to the code.
3. Add `.env.example` with a safe local default for every variable.
4. For a container, start from `assets/Dockerfile` and use the pipeline in `sandhata-docker-build`.
5. For CI, use the template in `sandhata-ci-efficiency` and replace its Python steps with `make lint coverage audit`. `coverage` already runs the unit tests, so CI doesn't need `test` as well.
6. If it serves an HTTP API, generate and commit its `openapi.json`, and check it in CI: `openapi-setup.md` in `sandhata-api-design` has the steps.

## Makefile targets

Use the same names as other Sandhata repos, so people, CI and AI agents all run the same thing:

| Target | Does |
|---|---|
| `make format` | `golangci-lint fmt` |
| `make lint` | Format check, linters and `go mod tidy -diff`: exactly what CI runs |
| `make test` | Unit tests with `-race` |
| `make coverage` | Unit tests, and fails below 100% |
| `make test-integration` | Integration tests, with the opt-in variable set. Fails if none passed |
| `make audit` | `govulncheck` |

Tool versions are pinned at the top of the Makefile and run with `go run <tool>@<version>`, so nobody needs a global install. golangci-lint's authors recommend their released binary over building from source; use it in CI, at the same version, if the build time matters.

## Container

`assets/Dockerfile` builds a static binary into a distroless image with no shell, running as uid 65532.
- `CGO_ENABLED=0` is what makes the binary static. If you need cgo, use the distroless `cc` image instead of `static`.
- `-trimpath` removes local paths from the binary.
- The image has no Python to run a smoke test with, so give the binary a `-version` flag and use that as the smoke test in `sandhata-docker-build`.

## Git hygiene

- Don't commit binaries, `.env`, keys or `*.pem`. Add them to `.gitignore`.
- Commit generated code only if the repo already does, and have CI check that it's up to date.
