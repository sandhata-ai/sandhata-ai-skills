# Using Sandhata skills with OpenAI Codex (and ChatGPT)

## 1. Install the skills

Codex discovers skills in these locations:

| Scope | Location |
|---|---|
| Repository | `.agents/skills/` in every directory from the current one up to the repo root |
| User | `~/.agents/skills/` |
| Admin (machine-wide) | `/etc/codex/skills/` |

```bash
git clone https://github.com/sandhata-ai/sandhata-ai-skills.git ~/sandhata-ai-skills

# Just for you, in every repo (symlinks: `git pull` in the clone updates them)
~/sandhata-ai-skills/scripts/install.sh --tool codex --scope user

# For a whole team: copy into a repo and commit the result
~/sandhata-ai-skills/scripts/install.sh --tool codex --scope project --target /path/to/repo
git -C /path/to/repo add .agents/skills && git -C /path/to/repo commit -m "chore: add Sandhata skills"

# Shared build machines or devboxes (admin)
sudo ~/sandhata-ai-skills/scripts/install.sh --tool codex --scope custom --target /etc/codex/skills
```

Older Codex releases read `~/.codex/skills` and `.codex/skills` instead. Upgrade Codex if the skills don't show up.

## 2. Set up the model tiers (one-off)

The Sandhata [model policy](../model-policy.md) uses an advanced model for planning and reviews, and a standard model for routine changes. Codex applies this through profiles (Codex 0.134 or later, CLI only):

```bash
cp ~/sandhata-ai-skills/configs/codex/sandhata-*.config.toml ~/.codex/
# Edit both files and set `model` to the models your organisation licenses.
```

## 3. Check the skills are loaded

Start Codex in your repo and run:

```
/skills
```

You should see `sandhata-code-review`, `sandhata-python`, `sandhata-review-before-push` and `sandhata-secure-ai-usage`.

## 4. Use a skill

You can use a skill in two ways:

- **Automatically:** just ask. Codex reads each skill's description and loads the full skill when your request matches it ("review my staged changes", "add a retry to the webhook client").
- **Explicitly:** mention the skill with `$`, for example `$sandhata-code-review`, or pick it from the `/skills` list. Do this when you want to be sure a skill is used.

### Example: review a pull request (advanced tier)

```bash
codex --profile sandhata-advanced
```
```
$sandhata-code-review Review PR #123 against origin/dev. Post the verdict summary and inline comments.
```

Codex runs the secret and coverage gates, does the adversarial pass, and posts one short summary plus inline comments with `gh`.

### Example: make a Python change, then a pre-push review

```bash
codex --profile sandhata-standard
```
```
$sandhata-python Implement issue #145: add a 10s timeout and retry with backoff to the provider client. Tests to 100% coverage.
```

When the change is ready, **before pushing**, start a separate reviewer run on the advanced profile (Codex has no built-in subagent with a pinned model, so a second run is the independent reviewer):

```bash
codex --profile sandhata-advanced
```
```
$sandhata-review-before-push Act as the reviewer. Review the diff of this branch against origin/dev with $sandhata-code-review. Report findings as path:line [SEVERITY] title / scenario / fix. Don't edit files or post to GitHub.
```

If the advanced model's quota is used up, start the reviewer with `codex --profile sandhata-standard -c model_reasoning_effort="high"` instead, and tell it that the quota is used up, or it can't approve. See the [model policy](../model-policy.md#when-no-advanced-model-is-available).

Paste the findings into the first session, let it fix them, and repeat until the reviewer reports no BLOCKER or MAJOR findings. Then push, and put the review record in the PR description.

## 5. Turn a skill off (without deleting it)

Add this to `~/.codex/config.toml`:

```toml
[[skills.config]]
path = "/Users/<you>/.agents/skills/sandhata-code-review/SKILL.md"
enabled = false
```

## 6. Repo instructions

Codex also reads `AGENTS.md` for repo-wide instructions. Keep short, always-true project rules there, and put task know-how in skills.

## ChatGPT (where skills are enabled for your workspace)

1. Run `~/sandhata-ai-skills/scripts/package_skills.sh`. It writes `dist/<skill>.zip`.
2. Upload the zip under the workspace's skills settings. On Business or Enterprise workspaces, an admin can provision it for everyone.
3. Pick the most capable model in the model selector for planning and review work.

## Recommended hooks

Add the Sandhata session-start, pre-tool guard and post-edit format hooks to a repository:

```bash
python3 ~/sandhata-ai-skills/scripts/install_hooks.py --target /path/to/repo --tool codex
```

Then run `/hooks` in Codex once and trust them. Commit `.sandhata/hooks/` and the config. They also block a push until a reviewer has approved the code. What the hooks do and their limits are in [hooks.md](../hooks.md).

## Troubleshooting

| Symptom | Fix |
|---|---|
| A skill isn't listed in `/skills` | Check it's under `.agents/skills/<name>/SKILL.md` (repo) or `~/.agents/skills/` (user), and run `python3 scripts/validate_skills.py` in the skills clone |
| A skill is listed but never used automatically | Invoke it explicitly with `$<skill-name>`. If the description doesn't match how people ask, open an issue on the skill |
| `--profile` has no effect | You need Codex 0.134 or later, and the CLI, not the IDE extension |
