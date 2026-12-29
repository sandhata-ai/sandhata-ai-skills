# Scanning, SBOM and attestations

## Where the scan goes

| Place | Use it? | Why |
|---|---|---|
| CI step after build, before push | **Yes, the gate** | Scans the finished image, with a fresh database, and stops the push |
| Weekly scan of the deployed image | **Yes** | New advisories appear for images nobody has rebuilt |
| Registry scanner (ECR, ACR and others) | Useful extra | Covers images from other sources, but only after the push |
| `RUN trivy …` in a Dockerfile stage | Optional, never the only scan | A cached layer hides new advisories, and BuildKit skips a stage the final image doesn't depend on |

## Policy (`scan-image.sh`)

| Check | Result |
|---|---|
| Any secret, of any severity | Fails |
| Critical vulnerability with a fix | Fails |
| OS past end of life | Fails |
| High vulnerabilities, and critical ones without a fix | Reported in the results. Plan the fix |
| Trivy can't run, or can't download its database | Fails with exit code `2` |

This matches the image-scan policy in `sandhata-python`. For an internet-facing service or one that handles personal data, consider `SCAN_FAIL_SEVERITY=HIGH,CRITICAL`. It is a list, not a threshold, so it must always include `CRITICAL`; the script rejects it otherwise. Tightening is a team choice; loosening it needs the AI Practice.

Exit codes: `0` passed, `1` the policy failed, `2` the scan itself didn't work.

The secret check runs separately because Trivy's `--severity` filter also hides secrets below that severity. It's a safety net only: Trivy finds secrets that match known patterns, not every secret.

## Exceptions
They go in `.trivyignore.yaml`. Trivy reads the YAML form only when it's passed with `--ignorefile`, which the script does.
```yaml
vulnerabilities:
  - id: CVE-2026-12345
    purls: ["pkg:deb/debian/libexample1"]
    statement: "Not reachable: we never parse this format. Owner: payments team. Ticket: ABC-123."
    expired_at: 2027-01-28
```
- Always give a `statement` with an owner, and an `expired_at` 30 days away at most. When it expires, the build fails again, which is the point. The script rejects an entry without both, and any layout other than the one above; the PR reviewer checks the reason and the 30 days.
- Limit it with `purls` or `paths` where you can. Never ignore a whole severity.
- Exceptions don't apply to the secret check. If a test fixture trips it, keep the fixture out of the image.
- In a public repository, keep exploitable details out of the statement.

## Keeping the scanner contained
In March 2026 attackers published malicious Trivy releases and images, and moved most `trivy-action` tags to code that stole credentials from CI runners (advisory GHSA-69fq-xp46-6x23). Images referenced by digest were not affected. So the script:
- runs Trivy from an image pinned by **digest**, not through a floating action tag or `latest`
- mounts the image tarball read-only, and passes no Docker socket, registry login or environment variables
- drops all capabilities

The workflow adds two more layers: the scan job's token is read-only, and the checksum is recorded **before** the scanner runs, so the publish job detects a changed file.

**Before bumping the digest,** read the Trivy security advisories and release notes, and compare the digest on Docker Hub with the one on `ghcr.io/aquasecurity/trivy`. Dependabot doesn't update digests inside shell scripts or `run:` steps, so use a Renovate custom manager or a recurring reminder for the Trivy, hadolint and BuildKit pins, and the `# syntax=` line of the Dockerfile.

**If a scanner or CI action you used is compromised:** stop the pipelines, rotate every credential those jobs could reach, check the registry for images you didn't push, and follow the security incident process.

## SBOM
The script writes a CycloneDX SBOM, `sbom.cdx.json`, from the same tarball. The workflow keeps it for 90 days, and also attaches it to the image when attestations are on. If they are off and you need it for longer, copy it to your own storage, or generate it again from the published digest. When the next big vulnerability is announced, it tells you which images contain the package without rescanning them all.

## Attestations and signing
The workflow uses GitHub artifact attestations: a signed statement of which commit and workflow built this digest, plus the signed SBOM. There are no keys to manage.
- **Public repositories:** on by default. The signature goes into a **public** log.
- **Private repositories:** needs GitHub Enterprise Cloud, which uses GitHub's private signing service. Set the repository variable `ATTEST_IMAGES` to `true` to turn it on.
- **Don't use keyless Cosign from a private client repository** without approval. It writes the repository and workflow names to a public log that can't be edited. Use Cosign with a key held in the client's KMS and the public log turned off.

A signature nobody checks protects nothing. Verify before deploying:
```bash
gh attestation verify oci://ghcr.io/<org>/<app>@sha256:<digest> --repo <org>/<repo>
```
