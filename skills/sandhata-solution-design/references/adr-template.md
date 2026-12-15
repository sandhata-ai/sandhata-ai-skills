# Architecture decision record (ADR) template

Write one ADR per **significant decision**: one that is expensive to reverse, affects more than one team or component, or that someone will later ask "why did we do it this way?" about. Small, local, easily reversed choices don't need one.

Keep ADRs in the repo, numbered and never rewritten: `docs/adr/0007-use-postgres-row-level-security.md`, with an index in `docs/adr/README.md`. Keep each to one or two pages. To change a decision, write a new ADR that **supersedes** the old one and update the old one's status line only. Keep rejected and superseded ADRs: they record why.

The format follows Michael Nygard's ADRs with MADR's decision drivers and confirmation.

```markdown
# ADR-0007: Use Postgres row-level security for tenant isolation

- **Status:** proposed | accepted | rejected | superseded by ADR-0012 | deprecated
- **Date:** 2026-12-15
- **Deciders:** names or roles
- **Design doc:** link, if any

## Context and decision drivers
The forces at play: the problem, constraints, requirements and facts that make this
decision necessary now. Neutral, no advocacy. Two to six sentences.

## Options considered
1. **Row-level security in Postgres**: one line on how it works.
2. **Tenant filter in every repository query**: ...
3. **Database per tenant**: ...

## Decision
We will use option 1, because ... (tie the reason to the context and the drivers).

## Consequences
- **Good:** what gets easier or safer.
- **Bad:** what gets harder, costs more or is now constrained.
- **Follow-ups:** work this creates (migrations, tests, docs), with issue links.

## Confirmation
How we'll check the decision is followed and still holds: a review step, an automated
test or fitness function (for example "every repository query runs under a tenant-scoped
role, checked by an integration test"), a metric, or a review date.

## Evaluation of options (optional)
| Driver | Option 1 | Option 2 | Option 3 |
|---|---|---|---|
| Isolation enforced outside app code | Yes | No | Yes |
| Operational cost | Low | Low | High |
| Migration effort | Medium | Low | High |
```

## Good ADR habits
- One decision per ADR. If you write "and we will also...", split it.
- State the decision drivers before the options, so the choice can't be reverse-engineered from a favourite.
- Record rejected options honestly, with their real strengths. The next reader may have a different context.
- Write it when the decision is made, not months later.
