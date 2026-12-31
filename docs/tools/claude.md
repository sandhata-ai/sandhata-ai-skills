# Using Sandhata skills with Claude

## Claude Code (CLI, desktop app, VS Code / JetBrains)

### Option A: plugin marketplace (recommended)

This repo is a Claude Code plugin marketplace. Run these inside Claude Code:

```
/plugin marketplace add sandhata-ai/sandhata-ai-skills
/plugin install sandhata-skills@sandhata-ai-skills
```

- To update: `/plugin marketplace update sandhata-ai-skills`
- Plugin skills are namespaced, for example `sandhata-skills:sandhata-code-review`.
- The repo is private, so your git credentials (`gh auth login` or SSH) need access to the `sandhata-ai` org.

**Roll it out to a whole project** by committing this to the project's `.claude/settings.json`, so teammates are prompted to install it:

```json
{
  "extraKnownMarketplaces": {
    "sandhata-ai-skills": {
      "source": { "source": "github", "repo": "sandhata-ai/sandhata-ai-skills" }
    }
  },
  "enabledPlugins": {
    "sandhata-skills@sandhata-ai-skills": true
  }
}
```

### Model tiers

The plugin, and `install.sh --tool claude`, also install three agents that pin a model ([model policy](../model-policy.md)):
- `sandhata-reviewer` (Opus, high effort): all reviews
- `sandhata-planner` (Opus, high effort): planning and design
- `sandhata-implementer` (Sonnet, medium effort): routine, well-specified changes

Run a review with `/sandhata-code-review` (it switches to Opus for that turn), or ask Claude to use the `sandhata-reviewer` agent. If the Opus quota is used up, see [how to fall back](../model-policy.md#when-no-advanced-model-is-available). For everyday sessions, `/model opusplan` plans on Opus and implements on Sonnet.

### Concise output

`sandhata-concise` is mandatory. Also turn on the built-in Concise output style: merge `configs/claude/settings.concise.json` (`"outputStyle": "Concise"`) into `~/.claude/settings.json`, or choose it in `/config` → Output style.

### Option B: install script

```bash
scripts/install.sh --tool claude --scope user                        # ~/.claude/skills (symlinks)
scripts/install.sh --tool claude --scope project --target <repo>     # <repo>/.claude/skills (copies)
```

### Check that it works

Run `/skills` in Claude Code to list the loaded skills. Then try a prompt that should trigger one, for example *"review my staged changes"*.

## Claude.ai and the Claude app (Pro, Team, Enterprise)

1. Run `scripts/package_skills.sh` to create `dist/<skill>.zip`.
2. Upload the zip in **Settings → Capabilities → Skills**. Code execution must be enabled.
3. **Team or Enterprise:** an org owner can provision skills for the whole organisation from the admin settings, so nobody has to upload them one by one. Ask the AI Practice.

## Claude API / Agent SDK

Skills can be uploaded through the Skills API, or placed in `.claude/skills` for Agent SDK projects. See the Anthropic docs, and talk to the AI Practice before you use skills in a client-facing product.

## Recommended hooks

Add the Sandhata session-start, pre-tool guard and post-edit format hooks to a repository:

```bash
python3 ~/sandhata-ai-skills/scripts/install_hooks.py --target /path/to/repo --tool claude
```

Commit `.sandhata/hooks/` and the config. They also block a push until a reviewer has approved the code. What the hooks do and their limits are in [hooks.md](../hooks.md).
