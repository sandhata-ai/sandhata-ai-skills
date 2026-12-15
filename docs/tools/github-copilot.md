# Using Sandhata skills with GitHub Copilot

Skills work in **Copilot CLI**, the **Copilot cloud/coding agent** and **agent mode in VS Code and Visual Studio**. Support in the IDEs depends on the version, so keep them updated.

| Scope | Location |
|---|---|
| Repository | `.github/skills/`. Copilot also reads `.claude/skills/` and `.agents/skills/`. |
| Personal (CLI and cloud agent) | `~/.copilot/skills/`. Copilot also reads `~/.claude/skills/`. |

## Install

```bash
scripts/install.sh --tool copilot --scope user                        # ~/.copilot/skills (symlinks)
scripts/install.sh --tool copilot --scope project --target <repo>     # <repo>/.github/skills (copies)
```

**For the cloud/coding agent, project scope is what counts.** The agent runs on GitHub's infrastructure and only sees skills committed to the repository.

The GitHub CLI also has a `gh skill` command (`gh` 2.90 or later, in preview) that can install skills from a repository. Run `gh skill --help` for the current syntax. The install script stays the supported route.

## Use it

- Copilot picks a skill automatically when your request matches its description.
- In Copilot CLI, run `copilot skill list` to see the loaded skills, or call one with `/sandhata-code-review`.
- In VS Code, open agent mode in Copilot Chat. Skills appear in the `/` menu.

## Duplicates

If a repo has the same skill in both `.claude/skills` and `.agents/skills` (from `--tool all`), Copilot may list it twice. That's harmless. To avoid it, install with `--tool copilot` only.

## Repo instructions

Copilot also reads `.github/copilot-instructions.md` and `AGENTS.md` for always-on instructions. Keep those short and put task know-how in skills.
