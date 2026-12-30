# Using Sandhata skills with GitHub Copilot and VS Code

Skills work in **agent mode in VS Code** (and Visual Studio), **Copilot CLI** and the **Copilot cloud agent** on GitHub. Keep VS Code and the Copilot extension up to date, because skill support is still changing between releases.

## 1. Install the skills and agents

| Scope | Location |
|---|---|
| Repository | `.github/skills/` (Copilot also reads `.claude/skills/` and `.agents/skills/`) |
| Personal (CLI and cloud agent) | `~/.copilot/skills/` (also `~/.claude/skills/`) |
| Custom agents | `.github/agents/*.agent.md` (repository), `~/.copilot/agents/` (personal, Copilot CLI) |

```bash
git clone https://github.com/sandhata-ai/sandhata-ai-skills.git ~/sandhata-ai-skills

# Recommended: project scope. It installs the skills AND the sandhata-reviewer, -planner and -implementer agents.
~/sandhata-ai-skills/scripts/install.sh --tool copilot --scope project --target /path/to/repo
git -C /path/to/repo add .github/skills .github/agents && git -C /path/to/repo commit -m "chore: add Sandhata skills and agents"

# Personal skills and agents for Copilot CLI (~/.copilot/skills, ~/.copilot/agents)
~/sandhata-ai-skills/scripts/install.sh --tool copilot --scope user
```

**For the cloud agent, project scope is what counts.** It runs on GitHub and only sees what's committed to the repository.

**Set the agent models once.** Open `.github/agents/sandhata-*.agent.md` (or `~/.copilot/agents/`) and set `model:` to names from your Copilot model picker: the most capable model for the reviewer and planner, a standard model for the implementer. The installer copies these files, so your edits stay local. Re-running it upgrades the agents and keeps your `model:` line. Files with other local edits are left alone unless you pass `--force`.

## 2. Check the skills are loaded

- **VS Code:** open Copilot Chat, switch to **Agent** mode, and type `/skills` to open the skills menu. The Sandhata skills should be listed. (Some older VS Code versions need the `chat.useAgentSkills` setting enabled.)
- **Copilot CLI:** run `/skills list`. After adding a skill, run `/skills reload` instead of restarting.

## 3. Use a skill

- **Automatically:** just ask in Agent mode. Copilot loads a skill when your request matches its description.
- **Explicitly:** type `/` followed by the skill name, for example `/sandhata-code-review`, then your request. This works in VS Code agent mode and in Copilot CLI.

## 4. Use the agents for the right model

The [model policy](../model-policy.md) uses an advanced model for planning and reviews, and a standard model for routine changes. The installed custom agents pin those models:

- **VS Code:** in the Chat view, pick the agent from the agents drop-down (`sandhata-reviewer`, `sandhata-planner` or `sandhata-implementer`). VS Code switches to the agent's model.
- **Copilot CLI:** run `/agent` and pick the agent, or start with `copilot --agent=sandhata-reviewer`. Restart the CLI after installing new agents.
- **Cloud agent:** it ignores the `model` field and uses its own default. Treat cloud-agent reviews as preliminary, and run the final review in VS Code or the CLI with `sandhata-reviewer`.

### Example: review a pull request (VS Code)

1. Pick **sandhata-reviewer** in the agents drop-down.
2. Type:
   ```
   /sandhata-code-review Review PR #123 against origin/dev. Post the verdict summary and inline comments with gh.
   ```
3. Copilot runs the secret and coverage gates, does the adversarial pass, and posts one short summary plus inline comments.

### Example: make a Python change, then a pre-push review

1. Pick **sandhata-implementer**, then:
   ```
   /sandhata-python Implement issue #145: add a 10s timeout and retry with backoff to the provider client. Tests to 100% coverage.
   ```
2. **Before pushing**, the implementer follows `sandhata-review-before-push` and hands the diff to `sandhata-reviewer`. If it doesn't, start a new chat with **sandhata-reviewer** and type:
   ```
   /sandhata-review-before-push Act as the reviewer. Review the diff of this branch against origin/dev with /sandhata-code-review. Report findings as path:line [SEVERITY] title / scenario / fix. Don't edit files or post to GitHub. When no BLOCKER or MAJOR is left, record your approval if the Sandhata hooks are installed.
   ```
3. Take the findings back to the implementer chat, fix them, and repeat until there are no BLOCKER or MAJOR findings. Then push, and put the review record in the PR description.

## 5. Repo instructions

Copilot also reads `.github/copilot-instructions.md` and `AGENTS.md` for always-on instructions. Keep those short and put task know-how in skills.

## Recommended hooks

Add the Sandhata session-start, pre-tool guard and post-edit format hooks to a repository:

```bash
python3 ~/sandhata-ai-skills/scripts/install_hooks.py --target /path/to/repo --tool copilot
```

This writes `.github/hooks/sandhata.json`, which Copilot CLI, the cloud agent and VS Code agent mode read. Commit `.sandhata/hooks/` and the config. They also block a push until a reviewer has approved the code. What the hooks do and their limits are in [hooks.md](../hooks.md).

## Troubleshooting

| Symptom | Fix |
|---|---|
| A skill isn't in `/skills` | Check the path (`.github/skills/<name>/SKILL.md`), update VS Code, and run `scripts/validate_skills.py` |
| Copilot CLI doesn't see user-level skills | Install with `--tool copilot --scope user` (to `~/.copilot/skills`). Copilot CLI doesn't read `~/.agents/skills`. |
| A skill appears twice | You installed it under both `.claude/skills` and `.agents/skills` (`--tool all`). It's harmless, or install with `--tool copilot` only. |
| An agent isn't using the expected model | Set `model:` in `.github/agents/<agent>.agent.md` to a name from your model picker. The cloud agent ignores it. |
