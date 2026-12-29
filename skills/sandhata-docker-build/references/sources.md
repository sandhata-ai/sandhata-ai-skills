# Sources

Written in December 2026. All the text and templates here are original.

- Sandhata: the container rules in `sandhata-python` (`references/security-and-dependencies.md`) and `sandhata-code-review` (hardening checklist, section 9). Keep the three in step.
- Docker documentation: building best practices, build secrets, cache, GitHub Actions attestations (docs.docker.com/build).
- Trivy documentation: filtering, `trivy image` options, telemetry (trivy.dev).
- Trivy security advisory GHSA-69fq-xp46-6x23 (March 2026 supply-chain compromise).
- GitHub `actions/attest` documentation: permissions, plan requirements, public and private signing.
- hadolint rules (github.com/hadolint/hadolint).

## Updating this skill
Check the pins in `assets/` at least every quarter: look at advisories, resolve the new digests, run the templates against a sample app, bump `metadata.version`, and record it in the repo `CHANGELOG.md`.
