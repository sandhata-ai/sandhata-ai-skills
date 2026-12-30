# Sources

Written in December 2026. All the text here is original. No published skill was copied.

## Sandhata
The language skills supplied the rules on unit and integration tests, 100% coverage, test data and flakiness. `sandhata-ci-efficiency` supplied when each suite runs. **Keep them in step:** if a shared rule changes there, change it here. Work on Sandhata's own applications supplied the emphasis on tenancy tests, streaming and voice, and stubbing paid providers.

## Published skills consulted
We read their outlines to check that this skill covers the same ground.

| Skill | Licence | Influence |
|---|---|---|
| anthropics/skills (`webapp-testing`) | See its `LICENSE.txt` | Look at the rendered page before choosing locators |
| currents-dev/playwright-best-practices-skill | MIT | References split by activity; a workflow for flaky tests that includes quarantine |

**Where we differ:** we don't wait for `networkidle`, a retry records a trace but never turns a run green, and every template is limited to a local address until someone changes that on purpose.

## Documentation
- Playwright 1.66: best practices, authentication, CI, configuration, test agents and the release notes from 1.55
- k6 v2.4: thresholds, open and closed models, arrival-rate executors, test types, automated testing and the v2.0 and v2.4 release notes
- Schemathesis 4: CLI, configuration, checks and stateful testing

## Checked by running
The templates were run on a small sample app in December 2026, and on copies of it with planted bugs. The browser tests caught a tenant leak and a refund that wasn't saved, Schemathesis caught an endpoint without a sign-in check, and k6 caught a slow endpoint and exited with 99. The advice on voice, WebRTC, SSO and Pact comes from practice and documentation, and wasn't tried here.

## Updating this skill
Every quarter, check the pins in `assets/` and the k6 image digest, Playwright's release notes for changed options, and whether typescript-eslint supports TypeScript 7 as `typescript` (then drop the alias, as in `sandhata-typescript`). Then bump `metadata.version` and record it in the repo `CHANGELOG.md`.
