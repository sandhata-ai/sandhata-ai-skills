# Using Sandhata skills with OpenAI (Codex and ChatGPT)

## Codex (CLI, IDE extension, cloud)

Codex discovers skills in these locations:

| Scope | Location |
|---|---|
| Repository | `.agents/skills/` in every directory from the current one up to the repo root |
| User | `~/.agents/skills/` |
| Admin (machine-wide) | `/etc/codex/skills/` |

Older Codex releases used `~/.codex/skills` and `.codex/skills`. If you're on an old version, upgrade, or copy the skills there too.

### Install

```bash
scripts/install.sh --tool codex --scope user                        # ~/.agents/skills (symlinks)
scripts/install.sh --tool codex --scope project --target <repo>     # <repo>/.agents/skills (copies)
```

For shared build machines or devboxes, an admin can install machine-wide:

```bash
sudo scripts/install.sh --tool codex --scope custom --target /etc/codex/skills
```

### Use it

- Codex picks a skill automatically when your request matches its description.
- To call one explicitly, mention it with `$`, for example `$sandhata-code-review`, or choose it from the skill picker.
- To turn a skill off without deleting it, add this to `~/.codex/config.toml`:
  ```toml
  [[skills.config]]
  path = "/Users/<you>/.agents/skills/sandhata-code-review/SKILL.md"
  enabled = false
  ```

### Repo instructions

Codex also reads `AGENTS.md` for repo-wide instructions. Keep short, always-true project rules there, and put task know-how in skills.

## ChatGPT (where skills are enabled for your workspace)

1. Run `scripts/package_skills.sh` to create `dist/<skill>.zip`.
2. Upload it under the workspace's skills settings. On Business or Enterprise workspaces, an admin can provision it for everyone.

Skills availability in ChatGPT depends on the plan. Check with the AI Practice which workspace we use.
