# Other CI systems, registries and architectures

## Any CI system
The rules carry over. What matters is the order and the separation:
1. **Build stage** (no registry credentials): lint, build to `image.tar`, record its SHA-256, smoke test, run `scan-image.sh`, store `image.tar` as a build artifact.
2. **Publish stage** (registry credentials, `main` only, depends on the first): check the SHA-256, `docker load`, push, record the digest.

Read `scan-image.sh`'s exit code directly. Don't pipe its output through another command without `set -o pipefail`, or the failure is lost.

## Azure DevOps
This is an outline to adapt, not a tested pipeline. The scan script needs a Linux agent with Docker.
```yaml
stages:
  - stage: build
    jobs:
      - job: build_scan
        pool: { vmImage: ubuntu-24.04 }
        steps:
          - checkout: self
            persistCredentials: false
          - bash: |
              set -euo pipefail
              docker buildx create --use --driver docker-container
              mkdir -p out
              docker buildx build --provenance=false --tag app:candidate \
                --output type=docker,dest=out/image.tar .
              echo "##vso[task.setvariable variable=sha;isOutput=true]$(sha256sum out/image.tar | cut -d' ' -f1)"
            name: image
          - bash: bash scripts/scan-image.sh out/image.tar scan-results
          - publish: out
            artifact: image
  - stage: publish
    dependsOn: build
    condition: and(succeeded(), eq(variables['Build.SourceBranch'], 'refs/heads/main'))
    # Check the hash from stageDependencies.build.build_scan.outputs['image.sha'],
    # then docker load, log in through a service connection that uses workload
    # identity federation, and push.
```

## Registries
| Registry | Sign in from CI |
|---|---|
| GitHub (GHCR) | The job's own `GITHUB_TOKEN` with `packages: write` |
| AWS ECR, Google Artifact Registry, Azure ACR | OIDC federation to a role that can push to this one repository. No long-lived keys |
| Docker Hub | An access token limited to this repository, stored as a CI secret |

Turn on immutable tags where the registry has them, and a retention rule that never deletes a deployed digest or its attestations. Ask before changing registry settings.

## Multi-architecture
Build for more than one platform only if you deploy to more than one: it multiplies build time and scans.

One tarball holds one platform, so either:
- **Preferred:** run the build-and-scan job once per platform on a native runner (`ubuntu-24.04`, `ubuntu-24.04-arm`). In the publish job, verify and push each image under its own tag, then join them: `docker buildx imagetools create --tag <repo>:sha-<commit> <repo>@<amd64-digest> <repo>@<arm64-digest>`.
- **Or** push to a separate quarantine repository that nothing deploys from, scan **every** platform there by digest, then copy to the release repository.

Vulnerabilities differ between platforms, so one platform's scan doesn't cover the other.

## Promotion and rollback
Build once. Moving to the next environment adds a tag to the same digest:
```bash
docker buildx imagetools create --prefer-index=false --tag <repo>:production <repo>@sha256:<digest>
docker buildx imagetools inspect <repo>:production --format '{{.Manifest.Digest}}'   # must print the same digest
```
- `--prefer-index=false` matters: without it, buildx wraps a single image in a new index with a **different** digest, one that was never scanned or attested.
- Deploy config refers to the **digest**. The `production` tag is only a pointer that tells people and the weekly rescan what's live. If the registry has immutable tags on, exempt this one tag, or set the repository variable `RESCAN_IMAGE` to the digest.
- To deploy the digest to Google Cloud Run in steps, and to go back, use `sandhata-cloud-deploy`.
- To roll back, deploy the previous digest. Don't rebuild an old commit: it can resolve to different packages.
