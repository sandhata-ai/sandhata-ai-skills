---
name: sandhata-docker-build
description: >-
  Build, debug, scan and publish container images the Sandhata way: hardened
  multi-stage Dockerfile, a CI pipeline that lints, builds, smoke-tests and
  scans with Trivy before anything is pushed, SBOM and provenance, promotion by
  digest and a weekly rescan. Use when working on, or answering any question
  about, a Dockerfile, .dockerignore, container image or image pipeline: finding
  out why an image build fails or a container exits, is killed or gets permission
  denied; writing a Dockerfile; build and publish workflows; when and how to
  scan; shrinking or hardening an image; signing and SBOMs; and CVEs in an
  image. Not for Kubernetes manifests, Terraform or deployment itself (use
  sandhata-cloud-deploy), not for
  cutting CI minutes in general (use sandhata-ci-efficiency), and not for
  reviewing a PR (use sandhata-code-review).
metadata:
  owner: ai-practice
  version: 0.1.4
  status: draft
  model-tier: adaptive
  adoption: optional
---

# Docker build pipeline

**The rule:** the image that was scanned is the image that ships. Build once, scan that exact file, push it only if it passes, then promote it by digest without rebuilding.

```
after the tests pass on main (and on PRs that change the image inputs)  main only
┌─ build job, read-only token ───────────────────────────────┐   ┌─ publish job ──────────────────┐
lint ─▶ build to image.tar ─▶ checksum ─▶ smoke test ─▶ Trivy ─▶ verify checksum ─▶ push ─▶ attest
                                                        weekly: rescan the deployed image
```

## Model
Routine work (a new service from the template, a base image bump) is standard-tier. Use an advanced model when changing publish permissions, signing, registry credentials, the scan gate or a vulnerability exception.

## Non-negotiables
1. **Scan between build and push, as its own CI step.** Not only as a `RUN` in the Dockerfile: layer caching hides new advisories there, and it doesn't see the finished image. See `references/scanning.md`.
2. **The scan is a gate.** It fails on any secret, on a critical vulnerability that has a fix, and on an end-of-life OS. A scanner error is a failure, never a pass.
3. **Separate the jobs.** The job that builds and scans has a read-only token. Only the publish job can write to the registry, and it runs only on `main`.
4. **Treat the scanner as untrusted.** Trivy's own releases, images and GitHub Action tags were hijacked in March 2026 to steal CI credentials. Pin it by digest, and give it the image file only: no Docker socket, no registry login, no cloud credentials.
5. **Pin everything by digest or commit SHA:** base images, CI actions, scanner, linter, BuildKit. Let a bot raise the updates, and wait about 7 days before taking a new release unless it fixes a vulnerability that affects you.
6. **No secrets in the image,** including in `ARG`, `ENV`, or a file deleted in a later layer. Use BuildKit secret mounts.
7. **Run as a numeric non-root user,** with application files owned by root.
8. **Never deploy `latest`.** Deploy a digest.

## Workflow

### 1. Look before writing
Read the existing Dockerfile, `.dockerignore`, CI files, lockfiles and deploy config. Find the runtime version, the registry, the target CPU architecture, and how the app starts. Extend the repo's own pipeline rather than adding a second one.

### 2. Dockerfile
Start from `assets/Dockerfile` (Python) and `assets/dockerignore` (save it as `.dockerignore`). For Go, Rust and TypeScript, start from the `Dockerfile` in the `assets/` of `sandhata-go`, `sandhata-rust` or `sandhata-typescript`. For other stacks, keep the structure and follow `references/dockerfile.md`.

### 3. Pipeline
Copy these into the repo, then adapt every line marked `ADAPT`:

| Asset | Goes to | Purpose |
|---|---|---|
| `assets/docker-build.yml` | `.github/workflows/` | Lint, build, smoke test, scan, publish, attest. Your CI workflow calls it: add the job shown at the top of the file |
| `assets/docker-rescan.yml` | `.github/workflows/` | Weekly scan of the deployed image |
| `assets/scan-image.sh` | `scripts/` | The Trivy gate. Same script locally, in CI and in the rescan |
| `assets/trivyignore.yaml` | `.trivyignore.yaml` | Vulnerability exceptions, with reason and expiry |
| `assets/dependabot.yml` | `.github/` | Update PRs for base images and actions (merge into an existing file) |

The rescan needs to know what is deployed. Promote an image to the `production` tag, or set the repository variable `RESCAN_IMAGE`, or its first run will fail.

For Azure DevOps, other CI systems, cloud registries or multi-architecture images, read `references/other-pipelines.md`.

The template pins were current in December 2026. **Look up the current releases and their security advisories before using them**, and resolve each digest yourself:
```bash
docker buildx imagetools inspect python:3.13-slim --format '{{.Manifest.Digest}}'
gh api repos/actions/checkout/commits/v7.0.1 --jq .sha
```

### 4. When it runs
Image builds are the expensive part of CI, so they run **after merge**. The template builds on:
- **every merge to `main`** that changes more than documentation, as a job that `needs` the full test suite: build, scan, publish. If the tests fail on `main`, nothing is built or published
- **a pull request only if it changes the image inputs** (Dockerfile, `.dockerignore`, lockfile, the pipeline itself): build and scan, no publish. These are the changes that break a build or bring in a vulnerability, so it's cheaper to find out before merging.

Application-only PRs rely on the normal tests. If the post-merge build fails, nothing is published and the last good image stays live: fix forward or revert straight away.

Because the PR trigger has a path filter, **don't make this workflow a required check**: GitHub leaves a path-filtered check pending, which blocks every other PR. The gate that matters is inside the workflow, since `publish` can't run unless `build` passed.

### 5. Run it locally before pushing
```bash
docker buildx build --provenance=false --output type=docker,dest=image.tar --tag app:candidate .
bash scripts/scan-image.sh image.tar scan-results
docker load --input image.tar
docker run --rm --network none --read-only --tmpfs /tmp --cap-drop ALL app:candidate python -c "import app"
```
Then prove that the gate works: scan an old image with known critical vulnerabilities and check that the script exits `1`. A gate nobody has seen fail isn't a gate.

## When the scan fails
1. **Fix it:** take a newer base image digest or upgrade the package. This clears most findings.
2. **Remove it:** if the package isn't needed at runtime, keep it in the build stage.
3. **Except it,** only if neither works: add the CVE to `.trivyignore.yaml` with a reason and an expiry of 30 days at most. A human owner approves it in the PR.

Never lower the severity, remove the gate or add `continue-on-error` to get a green build. A secret found in an image is a leak: **rotate it**, then remove it from the build.

## Output contract
```
Image: ghcr.io/<org>/<app>, python:3.13-slim@sha256:8ecf…, 148 MB, uid 10001
Pipeline: lint, build, smoke test, scan, publish and attest (main only), weekly rescan
Scan: 0 secrets, 0 fixable critical, 3 high (reported, not blocking), OS supported
Gate check: exits 1 on <known vulnerable image>
Exceptions: none
Not tested: the publish job (runs for the first time after merge)
```
Report only what you ran. If something wasn't tested, say so.

## References
- `references/dockerfile.md`: when writing or reviewing a Dockerfile, choosing a base image, caching, secrets or size, and **when a build fails or a container won't run**
- `references/scanning.md`: Trivy policy, exceptions, SBOM, attestations and what to do if a scanner is compromised
- `references/other-pipelines.md`: Azure DevOps and other CI, cloud registries, multi-architecture, promotion and rollback
- `references/sources.md`: where these rules come from
