# Governance

## Purpose

This repo is the **single source of truth** for AI skills recommended across Sandhata. A skill in `skills/` with `metadata.status: approved` is an organisation standard. Teams should use it rather than keep their own variant.

**Adoption.** Each skill declares `metadata.adoption`:
- `mandatory`: every Sandhata engineer installs it, whatever their stack. This covers planning and design, generic coding (practices that apply in any language) and review. Only the AI Practice can make a skill mandatory.
- `optional`: install it if you work on that stack. All language- and framework-specific skills are optional.

## Roles

| Role | Who | Responsibilities |
|---|---|---|
| **Maintainer** | AI Practice | Repo, tooling, CI, format and portability standards, cross-cutting skills, releases |
| **Skill owner** | A named practice (in `metadata.owner`) | Content is correct and current; reviews changes to its skills |
| **Contributor** | Anyone at Sandhata | Proposes and edits skills through PRs |

## Skill lifecycle

`draft` → `approved` → `deprecated` → removed

- **draft**: merged and usable, but not yet a standard. It may change without notice.
- **approved**: the organisation standard. The owner and the AI Practice have both signed off, and it has been tested in at least two supported tools.
- **deprecated**: being replaced. The description names the replacement. It's removed one release later.

## Review rules

- Every PR needs approval from the owning practice **and** the AI Practice.
- Promoting a skill to `approved` also needs the test notes (trigger and non-trigger prompts, tools tested) in the PR.
- The AI Practice reviews every skill's content at least **twice a year**.

## Naming

- Skills: `sandhata-<kebab-case>`, for example `sandhata-solution-design-doc`.
- Use a practice prefix only when a skill only makes sense inside one practice, for example `sandhata-qa-test-strategy`.

## Versioning and releases

- Each skill has its own `metadata.version` (semver).
- The library has a version in `.claude-plugin/plugin.json`. The AI Practice tags releases (`v0.2.0`, …) and records them in `CHANGELOG.md`.
- Consumers who pin a version should use release tags. Everyone else tracks `main`.

## Data and security rules

Skills are plain text that gets copied onto every user's machine and sent to AI providers. So:

1. **No client names, client data, personal data, credentials, tokens or internal hostnames.**
2. **No confidential commercial information**, such as rates, margins or contract terms.
3. Scripts in a skill must be readable, have no network calls without a clear purpose, and never fetch and run remote code.
4. A skill must not tell the AI to bypass security controls, approvals or permission prompts.

Report a breach of these rules to the AI Practice straight away. The skill will be removed and the history scrubbed if needed.

## Supported tools

The AI Practice keeps the tool guides in `docs/tools/` up to date. Adding a new tool means adding a guide, an `install.sh` target and a row in the README table.
