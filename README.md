# Sandhata AI Skills

The Sandhata-wide standard library of **AI agent skills**, owned by the **AI Practice** and contributed to by every practice.

A *skill* is a folder with a `SKILL.md` file holding instructions, plus optional scripts, templates and reference files. The AI loads a skill only when a task matches its description, so a skill is how we teach any AI assistant to do a task *the Sandhata way*: once, consistently, for everyone.

All skills here use the open **Agent Skills** format, so one skill works in every supported tool:

| Tool | Supported surfaces | How you get the skills |
|---|---|---|
| **Claude** (Anthropic) | Claude Code (CLI, desktop, IDE), Claude.ai / Claude app | Plugin marketplace, or the install script; zip upload for Claude.ai |
| **OpenAI** | Codex (CLI, IDE, cloud), ChatGPT where skills are enabled | Install script (`.agents/skills`); zip upload for ChatGPT |
| **Cursor** | Cursor agent | Install script (`.cursor/skills`, or the shared `.claude/skills`) |
| **GitHub Copilot** | Copilot CLI, cloud/coding agent, VS Code agent mode | Install script (`.github/skills`, `~/.copilot/skills`) |

> **Status:** v0.1 skeleton. The starter skills are examples to show the structure. Each owning practice must review and complete them before they count as standards.

---

## Quick start

Clone once:

```bash
git clone https://github.com/sandhata-ai/sandhata-ai-skills.git ~/sandhata-ai-skills
```

Then pick your tool. Each tool's guide in [`docs/tools/`](docs/tools/) has the details.

### Claude Code: plugin marketplace (recommended)

Inside Claude Code:

```
/plugin marketplace add sandhata-ai/sandhata-ai-skills
/plugin install sandhata-skills@sandhata-ai-skills
```

You get updates with `/plugin marketplace update sandhata-ai-skills`. See [docs/tools/claude.md](docs/tools/claude.md).

### Any tool: install script

```bash
# Personal install: skills are available in every project
~/sandhata-ai-skills/scripts/install.sh --tool all --scope user

# Project install: copies the skills into a repo so the whole team gets them
~/sandhata-ai-skills/scripts/install.sh --tool all --scope project --target /path/to/your/repo
```

`--tool` takes `claude`, `codex`, `cursor`, `copilot` or `all`. User installs use symlinks by default, so `git pull` in the clone updates them. Project installs copy the files so they can be committed.

| `--tool` | User scope | Project scope |
|---|---|---|
| `claude` | `~/.claude/skills` | `.claude/skills` |
| `codex` | `~/.agents/skills` | `.agents/skills` |
| `cursor` | `~/.cursor/skills` | `.cursor/skills` |
| `copilot` | `~/.copilot/skills` | `.github/skills` |
| `all` | `~/.claude/skills` + `~/.agents/skills` | `.claude/skills` + `.agents/skills` |

`all` installs to two shared folders that between them cover all four tools: Claude, Cursor and Copilot read `.claude/skills`, and Codex and Copilot read `.agents/skills`. Copilot may list a skill twice when both folders exist. That's harmless, but you can install with `--tool copilot` alone if it bothers you.

### Claude.ai or ChatGPT (web/app)

```bash
~/sandhata-ai-skills/scripts/package_skills.sh   # writes dist/<skill>.zip
```

Upload the zip under the app's skills or capabilities settings. On Team and Enterprise plans, ask an org admin to provision the skill for everyone.

---

## Using a skill

You don't need to do anything special. Ask for the task as you normally would, for example *"review this PR"*, and the assistant picks up the matching skill from its description. You can also call one by name, for example `/sandhata-code-review` in Claude Code or Copilot CLI, or `$sandhata-code-review` in Codex.

Run `/skills` in Claude Code or `copilot skill list` in Copilot to see which skills are loaded. Codex and Cursor list them in their skill pickers.

---

## What's in this repo

```
sandhata-ai-skills/
├── skills/                      # THE SKILLS: one folder per skill, each with SKILL.md
│   ├── sandhata-python/         #   SKILL.md + references/ + assets/ (the fuller example)
│   ├── sandhata-code-review/
│   └── sandhata-secure-ai-usage/
├── templates/skill-template/    # Copy this to start a new skill
├── scripts/
│   ├── install.sh               # Install skills for Claude / Codex / Cursor / Copilot
│   ├── validate_skills.py       # Lint every skill (CI runs this too)
│   └── package_skills.sh        # Zip skills for upload to Claude.ai / ChatGPT
├── .claude-plugin/              # Claude Code plugin + marketplace manifests
├── docs/
│   ├── tools/                   # Per-tool setup: claude, openai-codex, cursor, github-copilot
│   ├── authoring-guide.md       # How to write a good skill
│   └── governance.md            # Ownership, review, versioning, data rules
├── AGENTS.md                    # Instructions for AI agents working IN this repo
├── CLAUDE.md                    # Points Claude at AGENTS.md
├── CONTRIBUTING.md
└── CHANGELOG.md
```

### Skill catalogue

| Skill | Owner | Status | What it does |
|---|---|---|---|
| [`sandhata-python`](skills/sandhata-python/SKILL.md) | AI Practice | Draft | Sandhata Python standard: toolchain (uv, ruff), code, errors, logging, config, testing, supply chain |
| [`sandhata-code-review`](skills/sandhata-code-review/SKILL.md) | AI Practice | Draft | Adversarial PR review: a short verdict summary plus inline comments, 100% coverage gate, secret and `.env` checks, Sandhata hardening checklist |
| [`sandhata-secure-ai-usage`](skills/sandhata-secure-ai-usage/SKILL.md) | AI Practice | Draft | Guardrails for client data, secrets and confidentiality when using AI |

Keep this table up to date in every PR that adds or changes a skill.

---

## Contributing a skill (all practices)

1. Copy the template: `cp -r templates/skill-template skills/sandhata-<your-skill>`.
2. Fill in `SKILL.md` by following the [authoring guide](docs/authoring-guide.md).
3. Run `python3 scripts/validate_skills.py`.
4. Add the skill to the catalogue table above and to [CHANGELOG.md](CHANGELOG.md).
5. Open a PR. The owning practice and the AI Practice both review it.

The full process is in [CONTRIBUTING.md](CONTRIBUTING.md), and the rules are in [docs/governance.md](docs/governance.md).

## The non-negotiables

- **Skill names start with `sandhata-`**, are lowercase and hyphenated, and match their folder name.
- **No client names, client data, credentials or confidential material** in any skill. Skills are plain text and get copied onto many machines.
- **Use the standard format only.** Don't add tool-specific features unless you also document a fallback, so the skill keeps working in all four tools.
- **Every skill has an owning practice** recorded in its frontmatter `metadata.owner`.

## Support

Questions or proposals: open an issue in this repo, or contact the AI Practice.
