# Authoring guide: writing a good Sandhata skill

## 1. Anatomy

```
skills/sandhata-<name>/
├── SKILL.md          # required: frontmatter + instructions
├── references/       # optional: long docs the AI reads only when needed
├── scripts/          # optional: deterministic helpers the AI can run
└── assets/           # optional: templates, examples, boilerplate
```

## 2. Frontmatter

```yaml
---
name: sandhata-<name>                  # must match the folder name
description: >-                        # what it does + WHEN to use it (max 1024 chars)
  Does X the Sandhata way. Use when the user asks to ..., mentions ..., or is working on ...
metadata:
  owner: <practice>                    # e.g. ai-practice, engineering, qa, delivery
  version: 0.1.0
  status: draft                        # draft | approved | deprecated
  model-tier: standard                 # advanced | standard | light | adaptive (docs/model-policy.md)
  adoption: optional                   # mandatory (planning, generic coding, review; AI Practice approval) | optional (stack-specific)
# Advanced-tier skills only; read by Claude Code when the skill is run by name, ignored elsewhere:
model: opus
effort: high
---
```

Use only these fields. `name` and `description` are read by every tool. Tools that don't use the fields under `metadata` simply ignore them.

## 3. Write the description for triggering

The description is the **only** part the AI sees until it decides to use the skill. A good one:

- starts with what the skill produces or does
- lists the **trigger phrases and situations**: *"Use when the user asks to review a PR, review a diff, or check code before merging"*
- says when **not** to use the skill if it could be confused with another
- mentions file types or artefacts it works on

A bad description reads: *"Code review helper."* It's too vague, so the skill will never trigger reliably.

## 4. Write the body for an expert colleague

- **Imperative and specific**: "List findings ordered by severity" rather than "You might want to consider…"
- **Explain the why** behind non-obvious rules. Models follow rules better, and handle edge cases better, when they know the reason.
- **Define the output format** exactly, with a short example.
- **Keep it under about 500 lines.** Move long material into `references/*.md` and say *when* to read each file.
- **Stay portable.** Describe actions ("run the tests", "search the codebase"), not vendor tool names.
- **Use scripts for anything deterministic** (validation, scaffolding, formatting) instead of asking the model to improvise.

## 5. Test before you open a PR

| Check | How |
|---|---|
| Triggers | 3 or more realistic prompts that should use the skill. Does the tool load it? |
| Doesn't over-trigger | 2 or more nearby prompts that shouldn't use it. Does it stay quiet? |
| Output | Is the result in the specified format, and correct? |
| Portability | Repeat in at least two tools (Claude, Codex, Cursor, Copilot) |

Put the prompts you used and the results in the PR description.

## 6. Checklist

- [ ] Folder name equals `name`, which starts with `sandhata-`
- [ ] The description says what the skill does and when to use it
- [ ] `metadata.owner`, `version` and `status` are set
- [ ] No client or confidential data, and no secrets
- [ ] `python3 scripts/validate_skills.py` passes
- [ ] README catalogue and CHANGELOG are updated
