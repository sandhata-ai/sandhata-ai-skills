# Security and dependencies

## Adding or upgrading a dependency

1. Ask whether the standard library can do it. Libraries should have **zero or few** runtime dependencies.
2. Check the package's maintenance, its licence (no copyleft in distributed code without approval) and its download history. Typosquats are common.
3. Add it the repo's way:
   - uv project: `uv add <pkg>` (or `uv add --optional <extra> <pkg>`), then commit `uv.lock`.
   - Hashed requirements: add it to `requirements.in`, then run `make lock APP=<app>`. Never edit `requirements.txt` by hand.
4. **Review the lockfile diff like code.** A new transitive package or a big version jump is a supply-chain change, so mention it in the PR.
5. Prefer updates that are at least a few days old. Merge automated update PRs (Dependabot or Renovate) once CI passes and the changelog has been read.

## CI security checks (expected in every Python repo)

| Check | Tool | Policy |
|---|---|---|
| Secret scan | repo script, gitleaks or detect-secrets | Runs as a pre-commit hook **and** in CI (so `--no-verify` doesn't get a secret through). A false positive is allowed with an inline marker, for example `# secret-scan: allow` |
| SAST | Semgrep `p/default` | Fails on **new** findings. A false positive gets `# nosemgrep: <rule-id>` plus a reason |
| Dependency audit | `pip-audit -r requirements.txt` or on the lock | Fails on known vulnerabilities. An unfixable advisory gets `--ignore-vuln <ID>` with a comment saying why and when to revisit |
| Image scan | Trivy | Fails on critical vulnerabilities that have a fix |
| Weekly rescan | scheduled workflow | Re-runs the audits, because new advisories appear for code nobody has changed |

Pin the versions of these tools in CI (for example `pip install pip-audit==x.y.z`), and pin third-party GitHub Actions by commit SHA.

## If a secret leaks

Removing it from the file isn't enough. **Rotate it**, then tell the repo owner, and follow the security incident process.

## Containers

- Base image pinned **by digest**, updated by automated PRs.
- Runs as a **non-root** user. Application files are owned by root and read-only to the app.
- No secrets baked into images or build args.

## Code-level rules

- No `eval` or `exec` on input you didn't write. No `pickle` or `yaml.load` on untrusted data (use `yaml.safe_load`).
- `subprocess.run([...], check=True)` with an argument list. Never `shell=True` with interpolated input.
- Use parameterised SQL or the ORM. Never build SQL with f-strings.
- Validate every external input at the boundary (pydantic models, explicit checks). Check that an ID from outside is well-formed before using it in a path or query.
- Use `secrets` for tokens and `hmac.compare_digest` for comparing secrets, never `random` or `==`.
- **Security invariants documented beside the code are never weakened to make a test pass.** If one seems wrong, raise it with the owner.
