# Sources

Written in December 2026. All the text here is original. No published skill was copied.

## Sandhata
`sandhata-python` supplied the structure and the rules that don't depend on the language: rule zero, errors and log hygiene, timeouts, configuration and secrets, money, 100% coverage, separate integration tests, CI security checks, pre-push review. **Keep the shared rules in step:** if one changes there, change it here, in `sandhata-go` and in `sandhata-rust`.

Work on Sandhata's own TypeScript applications supplied the one-way import layers, the coverage floor that only goes up, exact dependency versions, and the emphasis on proxy routes, un-awaited forwards and tenant checks.

## Published skills consulted
We read their outlines and descriptions to check that this skill covers the same ground.

| Skill | Licence | Influence |
|---|---|---|
| vercel-labs/agent-skills (`react-best-practices`) | MIT | Request waterfalls and what crosses to the client matter more than memoising |
| wshobson/agents (`nodejs-backend-patterns`, `javascript-testing-patterns`) | MIT | Service concerns, testing topics |
| affaan-m/everything-claude-code (`react-testing`) | MIT | Finding elements by role, when to use a real browser |

**Where we differ:** coverage is 100% (some suggest 80%), integration tests fail rather than skip when their dependency is missing, and fakes are passed in rather than patched with module mocks.

For deeper React performance work, Vercel's skill can be piloted alongside this one, pinned like any third-party skill (see `docs/model-policy.md`).

## Documentation
The TypeScript 7.0 and 7.1 announcements, typescript-eslint's dependency versions page, the Vitest 5 coverage and migration guides, Node's TypeScript page, the npm 12 configuration and `approve-scripts` pages. The React, Next.js, Testing Library, Playwright and OWASP rules are established practice, not taken from one page.

## Updating this skill
This stack moves fast. Every quarter, check: whether typescript-eslint supports TypeScript 7 as `typescript` (then drop the alias), whether `eslint-plugin-jsx-a11y` accepts ESLint 10, which Node lines are in LTS, and the pins and digests in `assets/`. Then bump `metadata.version` and record it in the repo `CHANGELOG.md`.
