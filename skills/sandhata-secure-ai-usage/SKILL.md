---
name: sandhata-secure-ai-usage
description: >-
  Sandhata guardrails for handling client data, personal data, secrets and
  confidential material while working with AI assistants. Use whenever a task
  involves client code or documents, production data, logs, credentials,
  config files, customer records, or sharing content outside the repository
  (issues, PRs, chat, web tools), and when the user asks what is safe to paste
  into or share with an AI tool.
metadata:
  owner: ai-practice
  version: 0.1.1
  status: draft
  model-tier: adaptive
  adoption: mandatory
---

# Secure AI usage at Sandhata

<!-- DRAFT: the AI Practice and InfoSec must review this content and align it with Sandhata's information security policy before it is marked approved. -->

## When to use

- Working on client repositories, documents or data.
- Handling logs, database extracts, config files or anything that could hold secrets or personal data.
- Before posting content anywhere outside the local workspace: PRs, issues, chat, external web tools.

## Rules

1. **Never put secrets in output.** Don't print, commit, log or paste API keys, passwords, tokens, private keys or connection strings. If you find one in the code, stop and tell the user. Don't repeat its value. *Why:* AI transcripts and PRs are stored and indexed, so a leaked secret has to be rotated.
2. **Minimise client and personal data.** Use synthetic or masked data for examples, tests and fixtures. Never copy real customer records into prompts, tests, docs or skills.
3. **Keep client identity out of shared artefacts.** Don't name clients in public or org-wide content, such as skills, shared docs or public repos, unless the user confirms that's allowed.
4. **No unapproved external services.** Don't send client code or data to external websites, paste services or third-party APIs unless the user names the service and confirms it's approved for that client.
5. **Respect client-specific restrictions.** If the repo's `AGENTS.md`, `CLAUDE.md`, README or contract notes forbid AI use on certain files or data, follow them. Ask when it's unclear.
6. **Flag, don't fix silently.** When you spot a data or security risk, such as a hard-coded credential or personal data in logs, report it clearly with its location and a suggested fix.

## Before sharing content outside the workspace

Check:
- [ ] No secrets or credentials
- [ ] No real personal or customer data
- [ ] No client name or confidential commercial detail, unless confirmed as allowed
- [ ] The destination is one the user asked for

## Escalation

For a suspected leak of secrets or client data: stop, tell the user, and recommend they follow Sandhata's security incident process. <!-- TODO(InfoSec): link the incident process. -->
