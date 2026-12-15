# Sources

All text in this skill is original. Published skills were read for ideas only.

## Sandhata
- **Internal hardening review** (December 2026): the gap classes behind the hardening checklist.
- **Engineering rules from Sandhata's reference codebases**: definition of done, secret scan patterns and the `secret-scan: allow` marker, generic error shape, and logging rules (see the `sandhata-python` skill).
- **AI Practice decisions**: every review is adversarial, comments are inline with one short verdict summary first, unit test coverage is 100%, and secrets and `.env` files are blockers.

## Community practice consulted
- Trail of Bits, *differential-review* (CC BY-SA 4.0): an influence on risk-first triage, blast-radius checks, scrutiny of removed security code, the adversarial pass and the "rationalisations to reject" idea.
- Jesse Vincent, *superpowers* requesting-code-review (MIT): an influence on the three-tier severity, the explicit merge verdict and not marking nits as critical.
- Google Engineering Practices, *code review* guides (CC BY 3.0): an influence on reviewing every line in context, "Nit:" for optional comments, and judging changes by code health rather than taste.
