# Security and dependencies

## Adding or upgrading a package
1. **Ask whether the platform can do it.** Node and browsers have `fetch`, `structuredClone`, `crypto.randomUUID`, `AbortSignal`, `Object.groupBy`, `util.parseArgs` and a test runner.
2. **Check that it's the right package.** AI tools invent plausible names, and attackers register them. Look it up in the registry, and follow the link to its repository. Check the downloads, the last release, the licence (no copyleft in distributed code without approval) and how many packages it brings in.
3. Install that exact version: `npm install --save-exact <package>@<version>`. `assets/npmrc` ignores releases younger than three days, because hijacked ones are usually found quickly. That needs npm 11.10 or later; older versions print a warning and ignore it, so the template's `engines` refuses them. For an urgent security fix, use `--min-release-age=0` on that one command and say so in the PR.
4. **Review the lockfile diff like code.** Look for new packages, install scripts and `resolved` addresses outside your registry.
5. Let Dependabot or Renovate open the update PRs, with their own waiting period. Merge them once CI passes and the changelog has been read. Do major upgrades one at a time.
6. An entry in `overrides` needs its reason in the PR and an issue to remove it.

Never use `--force` or `--legacy-peer-deps` to get past an error. They hide the conflict, and the next install may resolve it differently.

**CI installs with `npm ci`** (or `pnpm install --frozen-lockfile`), never `npm install`.

**Install scripts are off.** They're how most hijacked packages do their damage. npm 11 runs them unless `.npmrc` has `ignore-scripts=true`. npm 12 blocks them, and `npm approve-scripts` records the exceptions in `package.json`. On npm 11, build the rare package that needs one with `npm rebuild <package> --ignore-scripts=false`.

With pnpm, the waiting period is `minimumReleaseAge`, in **minutes**, in `pnpm-workspace.yaml`.

## CI security checks (expected in every TypeScript repo)

| Check | Tool | Policy |
|---|---|---|
| Secret scan | repo script, gitleaks or detect-secrets | Runs as a pre-commit hook **and** in CI |
| SAST | Semgrep `p/default` | Fails on **new** findings. Suppress with `// nosemgrep: <rule-id>` plus a reason |
| Lint | typescript-eslint, type-checked rules | Fails on any finding. Suppress with `// eslint-disable-next-line <rule> -- <reason>`. No tool checks the reason, so reviewers do |
| Vulnerabilities | `npm audit --audit-level=high` | Fails on high and critical |
| Package integrity | `npm ci`, `npm audit signatures` | Fails on any mismatch |
| Image scan | Trivy (`sandhata-docker-build`) | Fails on critical vulnerabilities that have a fix |
| Weekly rescan | scheduled workflow | Re-runs the audits, because new advisories appear for code nobody has changed |

Pin third-party GitHub Actions by commit SHA. `npm audit` has no ignore list: if an advisory can't be fixed yet, record who accepted it and until when, and check the `--json` output against that list. Never run `npm audit fix --force`, which installs breaking versions.

## If a secret leaks
Removing it from the file isn't enough. **Rotate it**, then tell the repo owner, and follow the security incident process. The same goes for a secret that reached a browser bundle.

## Code-level rules
- **Commands:** `execFile("git", ["log", "--", path])` with separate arguments. Never `exec`, or `shell: true`, with input. A value that starts with `-` can still be read as a flag, so put `--` before it.
- **Files:** resolve the path with `realpath`, then check that it's still inside the folder you allow. `path.join` alone doesn't stop `..`.
- **HTML:** see `react.md`. Outside React, use `textContent`, never `innerHTML`, for data.
- **Objects from input:** don't deep-merge them or use their keys on a plain object: `__proto__` changes every object in the process. Parse with a schema, and use a `Map` for keys you don't control.
- **Mass assignment:** never spread a request body into a database update. Name the fields. `z.object` drops unknown keys, and `z.strictObject` refuses them.
- **URLs from users:** allow-list the hosts, refuse redirects, and check the address that DNS returned when you connect, so it can't lead to an internal address.
- **Regular expressions:** one nested repeat, such as `(a+)+$`, lets a short input block the whole process. Limit the input length first.
- **Random values:** `crypto.randomUUID()` or `crypto.getRandomValues()`, never `Math.random()`, for anything secret. Compare secrets with `crypto.timingSafeEqual`, on hashes of the two values, because it throws when the lengths differ.
- **JWTs:** verify with a maintained library, name the allowed algorithms, and check the expiry, issuer and audience. Decoding isn't verifying.
- **TLS:** never set `NODE_TLS_REJECT_UNAUTHORIZED=0` or `rejectUnauthorized: false`, tests included.
- **`eval`, `new Function` and `node:vm`** aren't a sandbox. Never give them input.
- **`postMessage`:** check `event.origin` on receipt, and name the target origin when sending. Never `"*"` with data that matters.
- **Security invariants documented beside the code are never weakened to make a test pass.** If one seems wrong, raise it with the owner.
