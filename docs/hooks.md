# Recommended agent hooks

Skills tell an AI assistant *how* to work. **Hooks** are commands the tool itself runs at fixed points in a session, whatever the model decides. Sandhata recommends three hooks in every repository where agents write code:

| Hook point | What the Sandhata hook does | Why |
|---|---|---|
| **Session start** | Gives the agent short repo facts: the Sandhata standards, the core rules for using few tokens (`sandhata-concise`), the branch, uncommitted changes, the last 3 commits, and your own notes from `.sandhata/session-notes.md` (gitignored) | The agent starts with the right rules and context, so you don't re-explain where you left off |
| **Before a tool runs** (pre-tool) | Blocks destructive or policy-breaking commands. Runs the secret scan before `git commit` and `git push`. **Blocks a push until a reviewer has approved the code** ([review gate](#the-review-gate)). Blocks reading secret files into the AI's context. | A deterministic guard rail that doesn't depend on the model remembering the rules |
| **When a turn ends** (stop, Claude Code only) | Shows you what the turn used in tokens, and adds it to a local log ([token use](#token-use)) | You see what a task costs, without spending tokens on the report |
| **After a file edit** (post-tool) | Formats the edited file with the repo's own formatter (`ruff format`, or `prettier` if it's installed in `node_modules`) | Consistent style without spending review time on it |

The idea comes from popular Claude Code setups, for example [this write-up of SessionStart, PreToolUse and PostToolUse hooks](https://theaiarchitects.com/blog/best-claude-code-skills). We ported it to all four tools with one shared script.

> **Hooks are guard rails, not a security boundary.** A determined agent or person can get around them, for example with an unusual shell construct or by editing the config. CI (secret scan, tests, 100% coverage) and human review still decide what merges.

## What the guard blocks

In Claude Code a block is a JSON answer; the other tools also get exit code 2 (see [below](#how-each-tool-runs-them)). Commands are tokenised quote-aware, and heredoc bodies are skipped, so text in commit messages, `grep` patterns or `echo` is never mistaken for a command. Commands inside `bash -c "…"` and `$(…)` are checked too.

| Rule | Examples blocked | Still allowed |
|---|---|---|
| Recursive delete of a broad path | `rm -rf /`, `rm -rf ~`, `rm -rf .`, `rm -rf *`, `rm -rf $HOME` | `rm -rf build/ dist/`, `rm -rf ./node_modules` |
| Discarding work | `git reset --hard`, `git clean -fdx`, `git clean -fdX` | `git reset --soft`, `git clean -fd` |
| Rewriting or deleting shared history | `git push --force`, `git push -f`, `git push origin +branch`, `--force-with-lease` to a protected branch (also with no refspec while on it), `git push origin --delete main`, `git push origin :main` | `git push --force-with-lease origin my-branch`, deleting your own branches |
| Skipping checks | `git commit --no-verify`, `git commit -n`, `git push --no-verify` | |
| Committing secrets | `git add .env`, `git add *.pem`, `git add -f …`, and **any commit or push whose changes contain a secret or forbidden file**. This uses the `check_pr_hygiene.py` scan from `sandhata-code-review`, with values masked. A push is compared with its upstream, `origin/HEAD`, or `origin/main` or `origin/master`. On a first push with no remote branch, every tracked file is scanned. | `git add .env.example` |
| Secrets into the AI's context | `cat .env`, `grep KEY .env`, `sed -n 1p .env`, `rg … .env.local`, `head ~/.ssh/id_rsa`, `cp .env x`, and the tool's own read or search of `.env*`, `*.pem`, `*.key` or credential files | `.env.example`, `*.pub`, `grep -rn ".env" src`, `rg -t py ".env"`, `cp .env.example .env`, writing with `> .env` or `sed -i` |
| Running untrusted code | `curl … \| bash`, `wget … \| sudo sh`, a download piped into `python`, `node`, `perl` or `ruby` | Download, read, then run |

### Env files that a repository keeps on purpose

Some repositories commit env files with settings but no secrets, such as `deploy/config/api.dev.env`. List their exact paths in `.sandhata/allowed-env-files`, one per line (`#` starts a comment):

```
deploy/config/api.dev.env
deploy/config/api.staging.env
```

- The hooks and the secret scan then allow these files. Everything else stays blocked, and only env files can be listed, not keys.
- The contents are still scanned, more strictly than elsewhere: in these files, a value without quotes counts too.
- **Listing a file is a person's decision,** because the AI can then read it. For reading and `git add`, the list and the file have to be on the remote's default branch. So an agent can't list a file for itself, and a new env file is added by a person. The secret scan already accepts the list of the commits it checks, because a reviewer sees it before the push.
- In a command that changes directory (`cd`, `env -C`, `sudo -D`), a relative path to a listed file stays blocked. Use the path from the current directory, or the full path.

### The review gate

A skill can be forgotten. In our tests, agents often pushed code without the review that `sandhata-review-before-push` asks for, so the guard checks it:

1. The author agent runs `git push`. If it would send code nobody has approved, the hook blocks it, names the files and says what to do.
2. A separate reviewer agent (`sandhata-reviewer`) reviews the change, and the author fixes the findings.
3. When no BLOCKER or MAJOR is left, the **reviewer** runs `python3 .sandhata/hooks/sandhata_hooks.py approve <files>`, and the push goes through. Without file names it approves every uncommitted and unpushed change, `--committed` takes only what is committed, and `--rev <branch or tag>` takes another branch. The block message shows the exact command.

- **What is checked:** the files changed by commits that are on no remote yet. Merging `main` into your branch doesn't add its files, except those that both sides changed.
- **What an approval covers:** the exact content of each file. Editing a file afterwards cancels its approval. Committing or amending doesn't, and neither does a rebase or merge, unless it changes that file's content. Approvals are kept in `.git/sandhata/approvals.jsonl`, on this machine only, and shared by all worktrees.
- **What needs none:** Markdown, reStructuredText, AsciiDoc and images. Markdown that instructs agents (such as `AGENTS.md`, `CLAUDE.md`, `SKILL.md`, files named `…prompt.md`, and anything under `agents/`, `prompts/`, `skills/`, `commands/`, `rules/` or `.claude/`) is reviewed like code. The hook can't recognise a comment-only change, so that needs an approval too.
- **How to write the push:** as its own command, not in one line with the `git commit`, `checkout` or `merge` before it, because the hook runs before any of them. Name the branch and the directory literally, or use `git push -u origin HEAD`. The hook refuses what it can't identify, such as `git push origin "$BRANCH"`, and says how to write it.
- **Your own work:** the hook can't tell who wrote the code, so it checks everything an *agent* pushes. A push from your own terminal is never checked. That is also the way to push without a review, once you've decided to.
- **Who can approve:** in Claude Code, the hook stops the main agent and `sandhata-implementer` from approving; a subagent, or a session started as the reviewer, may. Codex, Cursor and Copilot don't tell the hook which agent is running, so there it relies on the instructions.
- **Permission prompt:** the approval is an ordinary shell command, so your tool may ask before it runs. For unattended runs in Claude Code, allow `Bash(python3 .sandhata/hooks/sandhata_hooks.py approve:*)`.
- **Turning it off:** set `SANDHATA_REVIEW_GATE=off` in the environment the tool starts in, for example for a repository of throwaway experiments. Putting it in front of the push command has no effect.

To set the protected branches, use `SANDHATA_PROTECTED_BRANCHES` (default `main master`). To turn off the formatter, set `SANDHATA_HOOKS_FORMAT=0`.

**Known limits:**
- `git commit -a`, `git commit -o`, `git commit -i` and `git commit <paths>` stage files at commit time, so the scan before the commit doesn't see them. The scan before the push still does, and so does CI.
- The review gate sees `git push` only. A push through an API, a GitHub connector or a script isn't checked. It records that an approval was given, not how good the review was, and an agent that sets out to forge one can.
- The gate notices a commit, tag or merge made by `git` earlier in the same line, but not one made by another tool, as in `npm version patch && git push`. Push separately.
- An approval records the files as they are when the reviewer runs `approve`. Don't change them while a review is running.
- If git can't list the commits, the gate prints a warning and lets the push run.
- If the scanner is missing, times out (40 s) or hits a git error, the hook prints a warning and lets the command run. CI still scans.
- The command check tokenises like a shell, but it isn't one. Deliberate evasion (aliases, `eval`, scripts written to disk, `xargs`) gets through.

## Token use

In Claude Code, you see a line like this at the end of each turn:

```
Tokens: 310k new, 2.6M cached, 41k written | Opus 5.6 (main, reviewer) $2.60, 81% | Sonnet 5.6 (implementer) $0.60, 19% | 2 subagents | about $3.20 at list price
```

- **Which model did what:** every model of the turn, the most expensive first, with who used it, its cost and its share. `main` is the session itself; the other names are those of the subagents (`subagent` if the type isn't known). `compaction` is Claude Code's own summarising of a long conversation. If only the session ran, and on one model, you see just that model.
- **new:** context that the model read for the first time. **cached:** context that it read again, at a small part of the price. **written:** its output, including thinking.
- **Not a guess, and free:** the figures are those in the session's transcript, including subagents and compaction. The model doesn't count them, and the line isn't added to its context.
- **The price is an estimate** at [list price](https://platform.claude.com/docs/en/about-claude/pricing). It isn't your bill, above all on a subscription. If the script doesn't know a model's price, the line has no prices, and shows what each model wrote instead.
- **Interrupted turns** show no line. What they used is in the next line of the session, and so is a background agent's use after the turn ended.

Each line is also added to `.git/sandhata/usage.jsonl`. It has the time, the first part of the session ID, tokens and price per model and per agent, the names of the skills and agents used, and the number of subagents. It **never** has prompts, answers, code, file names or branch names. Next to it, `usage-state/` remembers what has been counted: the session ID, message IDs and names of transcript files, for 30 days. Neither is committed, and nothing is sent anywhere. To add it up by model, by role and by skill:

```bash
python3 .sandhata/hooks/sandhata_hooks.py usage-report --days 30
```

An operation that costs far more than others of its kind is worth a look: a long session, a change that is too large, or an advanced model for routine work. See [token budgets](model-policy.md#token-budgets-recommendations-not-hard-limits).

- **Turning it off:** set `SANDHATA_USAGE=off` in the environment the tool starts in.
- **What is missing:** the calls and fees behind web search and web fetch aren't in the transcript. After the last line of a session, for example when you interrupt a turn and then close it or use `/clear`, nothing is counted any more. `/usage` in Claude Code shows the session's full figures. Run it before `/clear`, which starts them again.
- **Limits:** Anthropic doesn't document the transcript's format. If it changes, the line disappears, and the turn goes on as normal. The turn in which you install the hook is counted from its start, and older turns aren't counted.
- **Other tools:** the hooks of Codex, Cursor and Copilot don't document token figures at the end of a turn, so this is for Claude Code only. For a whole team, use the admin console or Claude Code's OpenTelemetry metrics.

## Install

You need Python 3.9 or later on the PATH (the hooks call `python3`, or `python` in PowerShell). Hooks are normally installed **per repository** and committed, so the whole team and cloud agents get them. You can also turn them on [for yourself, everywhere](#for-yourself-in-every-session-claude-code).

```bash
# Skills, agents and hooks for every tool:
~/sandhata-ai-skills/scripts/install.sh --tool all --scope project --target /path/to/repo --hooks

# Or only the hooks, for one tool or all of them:
python3 ~/sandhata-ai-skills/scripts/install_hooks.py --target /path/to/repo --tool all
```

The installer:
1. Copies `sandhata_hooks.py`, `sandhata_usage.py` and the secret scanner into `<repo>/.sandhata/hooks/`.
2. **Merges** the hooks into each tool's config. Your existing hooks and settings are kept. Earlier Sandhata entries are replaced, so re-running it also upgrades.
3. Adds `.sandhata/session-notes.md` to `.gitignore`.
4. Changes nothing if an existing config file isn't valid JSON. Use `--dry-run` to preview.

Commit `.sandhata/hooks/` and the config files. The first agent push of that commit needs a review too.

### For yourself, in every session (Claude Code)

To have the hooks on by default wherever you work, also in repositories that don't have them:

```bash
python3 ~/sandhata-ai-skills/scripts/install_hooks.py --user
```

It copies the scripts to `~/.sandhata/hooks/` and merges the hooks into `~/.claude/settings.json`. New sessions use them. Run it again to upgrade.

- **In a repository with its own Sandhata hooks,** your personal ones stand back, so you see nothing twice. If that copy is older and lacks one, such as the token line, yours fills in. Only the guard always runs: the repository's own may be older, or not loaded. Both guards use the same approvals.
- **The review gate applies everywhere too:** an agent can't push from any repository until a reviewer has approved. Pushes from your own terminal aren't checked.
- **Formatting** with ruff happens only where the project configures ruff.
- **Outside a repository,** the token log is in `~/.sandhata/local/`.
- **Commands:** where the repository has no copy of the script, use the one in your home folder:
  - Token report: `python3 ~/.sandhata/hooks/sandhata_hooks.py usage-report --days 30`
  - Approval by a reviewer: `python3 ~/.sandhata/hooks/sandhata_hooks.py approve <files>`
  - For unattended reviews, allow that command, and also the full path that the block message shows: `Bash(python3 ~/.sandhata/hooks/sandhata_hooks.py approve:*)` and `Bash(python3 /Users/you/.sandhata/hooks/sandhata_hooks.py approve:*)`.
- **Windows:** CI runs the hook commands there in PowerShell, and the tests of the secret scan. We haven't tried a whole Claude Code session.
- **Taking them out:** the same command with `--remove`. The logs stay.

This is for you alone. Colleagues and cloud agents get the hooks only from a repository that has them committed.

## How each tool runs them

One script handles all four tools. It reads each tool's JSON on stdin and answers in the format that tool expects.

| | Claude Code | OpenAI Codex | Cursor | GitHub Copilot (CLI, cloud agent, VS Code) |
|---|---|---|---|---|
| **Config file** | `.claude/settings.json` (merged) | `.codex/hooks.json` (merged) | `.cursor/hooks.json` (merged) | `.github/hooks/sandhata.json` (own file) |
| **Session start** | `SessionStart` (startup, resume, clear, compact): plain text on stdout | `SessionStart`: plain text on stdout | `sessionStart`: `{"additional_context": …}` | `sessionStart`: `{"additionalContext": …}` |
| **Pre-tool guard** | `PreToolUse`, matcher `Bash\|Read` | `PreToolUse`, matcher `Bash` | `beforeShellExecution` (`failClosed: true`) and `beforeReadFile` | `preToolUse` (every tool; the script ignores non-shell, non-read tools) |
| **Post-edit format** | `PostToolUse`, matcher `Edit\|Write\|MultiEdit` | `PostToolUse`, matcher `Edit\|Write` (covers `apply_patch`) | `afterFileEdit` | `postToolUse` |
| **End of a turn** | `Stop`: `{"systemMessage": …}`, shown to the user only | Not used | Not used | Not used |
| **How a block works** | JSON with `"permissionDecision":"deny"`; the command itself always exits with 0 | Exit 2, reason on stderr | Exit 2, plus `{"permission":"deny", …}` | Exit 2, plus `{"permissionDecision":"deny", …}` |
| **Before first use** | Nothing. Review it in `/hooks`. | **Trust the hooks once with `/hooks`** (Codex asks again whenever a hook changes) | Restart Cursor. Check **Settings → Hooks**. | Nothing for CLI and cloud agent. VS Code: hooks are in preview; keep `chat.useHooks` on. |

### Tool-specific notes
- **Claude Code:** project hooks run for everyone who starts it in the root of the repo; in a subfolder, Claude Code doesn't load them. The settings and the scripts belong together: update both with the installer, because an older script with newer settings doesn't block. Personal additions go in `.claude/settings.local.json`. The plugin deliberately **doesn't** turn hooks on automatically, because hooks run commands and the team should opt in by committing them.
- **Codex:** hooks are on by default (`[features] hooks = true`). Project hooks load only when the project is trusted.
- **Cursor:**
  - Cursor may also read `.claude/settings.json`. We haven't tested what our Claude Code hooks do there, above all on Windows. If they get in the way, turn off the import of Claude Code hooks in Cursor's settings.
  - The shell guard is set to fail closed. If `python3` is missing, shell commands are blocked rather than run unguarded.
  - `sessionStart` needs a recent Cursor. Older versions report "Unknown hook type" and skip it, while the guard and format hooks still work.
- **Copilot:**
  - The cloud agent runs only `bash` hooks, and only from `.github/hooks/`.
  - A crash in a `preToolUse` hook denies the tool call.
  - Copilot CLI and VS Code also read `.claude/settings.json`. Our hooks there step aside for Copilot, so nothing runs twice, and a repository that has only the Claude Code hooks doesn't affect Copilot users. For Copilot, install its own config with `--tool copilot`.
  - That was different before 0.22.0: on Windows the hook failed, and Copilot then denies every command. Re-run the installer in repositories with an older copy.

## Optional hooks we don't ship

The same write-up suggests more hooks. They're useful for individuals, but they depend on personal services, so they aren't part of the standard:
- **Stop or agent-stop:** post a summary to Slack or Teams when a long task finishes.
- **Notification:** a phone push (for example ntfy) when the agent needs approval.
- **User prompt submit:** warn when a prompt lacks a target file or acceptance criteria.

Add them in your personal config (`~/.claude/settings.json`, `~/.codex/hooks.json`, `~/.cursor/hooks.json`, `~/.copilot/hooks/`). **Never** put webhook URLs or tokens in a committed file: read them from environment variables.

## Updating the policy

The rules live in `hooks/sandhata_hooks.py` (`check_command`). Change them through a PR with tests in `tests/test_hooks.py`. The prices for the token line are in `hooks/sandhata_usage.py` (`PRICES`), with tests in `tests/test_usage.py`: update them when Anthropic changes a price or releases a model. Teams pick up a new version by re-running the installer.
