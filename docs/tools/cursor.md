# Using Sandhata skills with Cursor

## 1. Install the skills

Cursor's agent discovers skills in these locations:

| Scope | Location |
|---|---|
| Project | `.cursor/skills/`. Nested directories scope a skill to files under them. |
| User | `~/.cursor/skills/` |
| Also read (compatibility) | `.claude/skills/`, `.codex/skills/`, `~/.claude/skills/`, `~/.codex/skills/` |

```bash
git clone https://github.com/sandhata-ai/sandhata-ai-skills.git ~/sandhata-ai-skills

# Just for you, in every project (symlinks: `git pull` in the clone updates them)
~/sandhata-ai-skills/scripts/install.sh --tool cursor --scope user

# For a whole team: copy into a repo and commit the result
~/sandhata-ai-skills/scripts/install.sh --tool cursor --scope project --target /path/to/repo
git -C /path/to/repo add .cursor/skills && git -C /path/to/repo commit -m "chore: add Sandhata skills"
```

A repo already set up with `--tool all` (which writes `.claude/skills`) works in Cursor with nothing extra.

Then **restart Cursor**, or run **Developer: Reload Window**.

## 2. Check the skills are loaded

Open **Cursor Settings → Rules** (the Skills section). The Sandhata skills should be listed. If one shows up as a Rule instead of a Skill, its frontmatter is invalid: run `python3 scripts/validate_skills.py` in the skills clone.

## 3. Choose the model (Cursor has no file-level model control)

Cursor doesn't let a skill or agent file pick the model, so you choose it yourself ([model policy](../model-policy.md)):
- **Planning, design and any review:** pick the most capable model (Claude Opus or Fable, or the strongest available) in the chat's model picker **before** you start.
- **Routine, well-specified changes:** a standard model (Claude Sonnet or equivalent).

Skills on the advanced tier say so in their output when they think they're running on a lower tier.

## 4. Use a skill

Open the **Agent** chat. Then either:

- **Automatically:** just ask. The agent loads a skill when your request matches its description ("review my staged changes").
- **Explicitly:** type `/` and start typing the skill name, for example `/sandhata-code-review`, then add your request. Do this when you want to be sure a skill is used.

### Example: review a pull request

1. Choose the most capable model in the model picker.
2. In Agent chat:
   ```
   /sandhata-code-review Review PR #123 against origin/dev. Post the verdict summary and inline comments with gh.
   ```
3. The agent runs the secret and coverage gates, does the adversarial pass, and posts one short summary plus inline comments. It needs the `gh` CLI signed in to GitHub. Without it, the review appears in chat in the same format.

### Example: make a Python change, then a pre-push review

1. Choose a standard model, then in Agent chat:
   ```
   /sandhata-python Implement issue #145: add a 10s timeout and retry with backoff to the provider client. Tests to 100% coverage.
   ```
2. When the change is ready, **before pushing**, open a **new chat** (so the reviewer has fresh context), choose the **most capable model**, and run:
   ```
   /sandhata-review-before-push Act as the reviewer. Review the diff of this branch against origin/dev with /sandhata-code-review. Report findings as path:line [SEVERITY] title / scenario / fix. Don't edit files or post to GitHub. When no BLOCKER or MAJOR is left, record your approval if the Sandhata hooks are installed.
   ```
3. Paste the findings back into the first chat. Let it fix them, and repeat step 2 until the reviewer reports no BLOCKER or MAJOR findings.
4. Push, and put the review record in the PR description, noting that the reviewer ran in a separate chat.

## Rules and skills

Cursor Rules (`.cursor/rules/*.mdc`) are for always-on or file-scoped project conventions. Skills are for task know-how that loads only when needed. Don't copy skill content into rules.

## Recommended hooks

Add the Sandhata session-start, pre-tool guard and post-edit format hooks to a repository:

```bash
python3 ~/sandhata-ai-skills/scripts/install_hooks.py --target /path/to/repo --tool cursor
```

Then restart Cursor and check **Settings → Hooks**. Commit `.sandhata/hooks/` and the config. They also block a push until a reviewer has approved the code. What the hooks do and their limits are in [hooks.md](../hooks.md).

## Troubleshooting

| Symptom | Fix |
|---|---|
| A skill is in Settings but not in the `/` menu | Install it under `.cursor/skills/` (`--tool cursor`) rather than `.agents/skills/`, then reload the window. Some Cursor versions don't list `.agents/skills` in the menu. |
| A skill is listed as a Rule | Its frontmatter is invalid. Run `scripts/validate_skills.py`. |
| A skill is never used automatically | Invoke it explicitly with `/<skill-name>`. |
