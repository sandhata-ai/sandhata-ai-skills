---
name: sandhata-your-skill-name
description: >-
  One sentence on what this skill does and produces. Use when the user asks to
  <trigger phrase 1>, <trigger phrase 2>, or is working on <situation>. Do not
  use for <nearby task that a different skill covers>.
metadata:
  owner: your-practice
  version: 0.1.0
  status: draft
  model-tier: standard         # advanced | standard | light | adaptive (see docs/model-policy.md)
  adoption: optional           # mandatory (everyone, AI Practice approval) | optional (by stack)
# Optional, Claude Code only (applies when the skill is run by name). Other tools ignore these:
# model: opus                  # set for advanced-tier skills
# effort: high
---

# <Skill title>

<!--
  Copy this folder to skills/sandhata-<name>/, then:
  - set `name` to the folder name
  - write the description for triggering (see docs/authoring-guide.md)
  - replace every <placeholder>, then delete this comment
-->

## When to use

- <Situation 1>
- <Situation 2>

## Steps

1. <First thing to do, and why it matters>
2. <Next step>
3. <Final step>

## Output format

<Describe exactly what the result looks like. Include a short example.>

```
<example output>
```

## Rules

- <Non-obvious rule> — *why:* <reason>
- <Another rule>

## References

- `references/<file>.md` — read when <condition>. Delete this section if unused.
