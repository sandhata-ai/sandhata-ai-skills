# Contributing to Sandhata AI Skills

Every practice can contribute skills. The AI Practice maintains the repo, the tooling and the cross-cutting skills.

## Before you start

- Check the catalogue in [README.md](README.md) and the open issues, to avoid duplicating a skill.
- For a new skill, **open an issue first** using the "Skill proposal" format below. That way the owner, scope and name are agreed before anyone writes it.

### Skill proposal (issue body)

```
Name:        sandhata-<name>
Owner:       <practice>
Problem:     What do people do repeatedly that AI should do our way?
Trigger:     When should the AI use this skill? (becomes the description)
Inputs/outputs: What goes in, what comes out
Out of scope: ...
```

## Workflow

1. Create a branch: `skill/<name>` for new skills, `fix/<name>` for changes.
2. Copy the template:
   ```bash
   cp -r templates/skill-template skills/sandhata-<name>
   ```
3. Write the skill by following [docs/authoring-guide.md](docs/authoring-guide.md).
4. Test it in **at least two** of the supported tools (Claude, Codex, Cursor, Copilot). Install it with `scripts/install.sh --scope project --target <a scratch repo>`, then:
   - check that it **triggers** on 3 or more realistic prompts that should use it
   - check that it **doesn't trigger** on 2 or more prompts that shouldn't use it
   - check that the output follows the instructions

   Record what you tried in the PR description.
5. Run the validator:
   ```bash
   python3 scripts/validate_skills.py
   ```
6. Update `README.md` (the catalogue table) and `CHANGELOG.md`.
7. Open a PR using the template. You need these reviews:
   - **1 reviewer from the owning practice** (content correctness)
   - **1 reviewer from the AI Practice** (format, portability, safety)

## Changing an existing skill

- Bump `metadata.version` in the frontmatter: **patch** for wording fixes, **minor** for new behaviour, **major** for changed outputs that people depend on.
- Explain in the PR what changes for users.

## Retiring a skill

Set `metadata.status: deprecated` and say in the description what replaces it. Remove the skill one release later and note it in `CHANGELOG.md`.
