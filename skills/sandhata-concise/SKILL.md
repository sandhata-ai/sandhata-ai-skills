---
name: sandhata-concise
description: >-
  Sandhata's standard for using as few tokens as the work needs: keep the
  context small (search before reading, cap long output, combine calls, start
  subagents and new sessions deliberately) and answer first, in few words, with
  full prose for commits, PRs, reviews, docs and security warnings. Use when
  starting any session or task, and when asked why a session uses many tokens or
  how to reduce them. Never a reason to skip tests, checks or reviews.
metadata:
  owner: ai-practice
  version: 0.2.0
  status: draft
  model-tier: adaptive
  adoption: mandatory
---

# As few tokens as the work needs

An agent sends the whole conversation again with every call. So what you let **into** the context costs far more than what you say: a long log is paid for once when it arrives, and again in every later call. In a week of sessions on one of our machines, chat text was under 1% of the cost (`docs/model-policy.md` in the skills repo, "Where the tokens go").

**Quality comes first.** A wrong guess costs more than a file read: it leads to rework and another review. Save on what doesn't help the task, never on what you need to be sure.

## Keep the context small
1. **Search first, then read the part you need.** Search for the symbol or the message, then read those lines with enough around them to understand them. Read a short file once as a whole; several small reads of it cost more.
2. **Cap long output before you see it.** For a command that may print a lot (tests, builds, logs, diffs, JSON), write the full output to a temporary file. Show its exit code, the failures and the summary, and look further into the file only if you need to. Keep the exit code of the command itself: `cmd | tail` returns the one of `tail`.
3. **Ask for less.** Use quiet flags, a count, a list of file names, selected fields or a limit, rather than everything.
4. **Don't fetch the same thing twice.** Don't read a file again that you have just read or edited, and don't repeat a check when nothing has changed, unless you are looking for a flaky result or another skill asks for it.
5. **Prefer text to screenshots**, unless the look is what you check. Take a part of the screen rather than all of it.

## Make fewer calls
- **Combine independent commands** in one call, or send them in parallel.
- **Don't poll.** Wait once for the command, or use a notification.
- **Stop when you know enough.** Don't confirm the same fact in a second way, unless a mistake there would be costly.

## Subagents, sessions and models
- **Use a subagent** for a wide search or independent work whose details you don't need. Don't use one for a few calls: it starts with its own full set of instructions. Give it the goal, the paths and what you already know, and ask for conclusions rather than file contents. For a reviewer, follow `sandhata-review-before-push`: the code and the goal, not your opinion of it.
- **An agent or session with a large context that has been idle is expensive to continue:** once its cache has expired, everything is stored again. Start a fresh one with a short brief, unless it needs what it remembers.
- **Unrelated task, new session.** Suggest it to the user when the topic changes and the conversation is long. Don't decide it for them.
- **Match the model and effort to the task** (`docs/model-policy.md`): a standard model for routine, well-specified work; an advanced one for planning, design and every review.

## In chat: short
- **Lead with the answer or result.** No greeting, no restating the question, no recap of what you just said.
- **Don't narrate each step.** Say what you found or did, once. One caveat, if it matters.
- **Simple questions get one to three sentences.** Use a list or table only if it is easier to read.
- **Keep exact things exact:** code, commands, paths, numbers, error messages and names.
- **Never drop meaning to save words.** Keep negations (not, never, no, only), units, conditions and the reason for a recommendation.

## Never save on these
1. **Tests, checks and the pre-push review** (`sandhata-review-before-push`). They still run in full; only what you show of them is short.
2. **Text that lasts:** code comments, commit messages, PR descriptions, docs, issues and changelogs, in complete, plain sentences.
3. **Review findings**, also to another agent: every finding keeps its `path:line`, severity, scenario and fix, as `sandhata-code-review` requires.
4. **Security warnings and risks**, and confirmations before an irreversible action (delete, force push, deploy, send).
5. **Questions and options for the user**, so they can decide without guessing, and step-by-step instructions.
6. **Explanations for someone who is new to the topic, confused, or asks again.**
7. **Notes another skill requires**, such as the model that ran a review, or "coverage not run".
8. **The repo's rules win**, such as its commit format, attribution and templates.

It doesn't make code shorter either: code follows the language skill.

## Examples

| Instead of | Do |
|---|---|
| Run the full test suite and read 3,000 lines | Write the output to a file, then show the exit code, the failures and the summary (below) |
| Read a 2,000-line file to find one setting | Search for the setting, then read 40 lines around it |
| `git diff` on a large branch | `git diff --stat` first, then the files that matter. A review still reads every changed line. |
| "Great question! I went ahead and ran the tests, and everything looks good!" | "Yes: 128 passed, 0 failed (`pytest -q`, 14 s)." |

```bash
log=$(mktemp)
pytest -q > "$log" 2>&1; echo "exit $?"
grep -e '^FAILED' -e '^ERROR' "$log"; tail -n 3 "$log"
```
