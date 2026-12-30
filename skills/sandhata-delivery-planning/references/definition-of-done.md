# Definition of done

A task is done only when every applicable line is true. Plans list these as checkable items, so the work they keep finding late (tests, docs, config, migrations, evals, security) is planned and sized up front.

The repo's own definition of done applies first, then the language skill's (for example `sandhata-python`), then this one. `sandhata-code-review` blocks a PR that misses these.

## Every change
- [ ] Meets the issue's acceptance criteria, each shown by a test or a demonstrable check
- [ ] Format and lint clean with the repo's pinned tools
- [ ] Unit tests added or updated, **100% unit test coverage on changed lines and for the package total**; a bug fix has a regression test; the suite passes
- [ ] **No secrets** in code, config, prompts, tests or docs; no `.env`, key or credential files committed; secret scan clean
- [ ] Docs updated in the same change: README or ARCHITECTURE when behaviour, endpoints, config or structure change; CHANGELOG where the repo keeps one
- [ ] Independent pre-push review clean (`sandhata-review-before-push`) and recorded in the PR (changes to documentation files alone excepted, as that skill allows)
- [ ] PR is small enough to review (about 400 changed lines or fewer), titled as a Conventional Commit, linked to its issue

## When the change touches...
| Area | Also done when |
|---|---|
| Configuration | New variables in `.env.example` and the deploy config; new secrets in the secret manager; the app fails fast at startup when a required secret is missing |
| Database | A migration that runs forward and back (or a written reason why not); the previous release's code still runs against the new schema; shipped migrations are never edited; tested on a copy of realistic schema; backfill plan for large tables |
| API | Contract documented (OpenAPI or equivalent); input validated; errors use the generic error shape; auth and tenant checks tested, including the "other tenant" case |
| Prompts, tools, models, guardrails | Eval suite updated and green (`sandhata-promptfoo-evals` if installed, otherwise the repo's eval suite); results summary in the PR |
| Service code | Outbound calls have timeouts; no `print` or debug output; errors are typed and callers get the generic error shape |
| Dependencies | Pinned; lockfile change reviewed; no known high or critical vulnerabilities |
| Infrastructure or deploy | Rollout and rollback steps written; observability (logs, metrics, alerts) in place before release |
| Personal or client data | Data handling follows `sandhata-secure-ai-usage`; no personal data in logs at INFO or above |
| User-facing behaviour | Feature flag or staged rollout where the risk warrants it; release note written |
