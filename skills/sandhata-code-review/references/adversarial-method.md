# The adversarial method

Every Sandhata review is adversarial. The reviewer's job is to **find the way this change fails** before production does. Approval is what's left when a serious attempt to break the change has failed.

## Posture

- **Assume the change is broken until shown otherwise.** The author's description is a claim to verify, not a fact.
- **Attack it, don't read it.** For every changed function, ask what input, timing, caller or failure makes it misbehave, and then try to build that case.
- **Stay evidence-bound.** Adversarial doesn't mean hostile in tone or speculative in content. Every finding has a reachable scenario. Comments are about the code, never the author.

## Personas: review the change as each of these

| Persona | Asks |
|---|---|
| **External attacker** | Can I reach this without a token? Can I forge, replay or guess one? Can I inject SQL, prompt text, a URL (SSRF), a path or a NaN? Can I enumerate accounts? Can I brute-force without being rate-limited? |
| **Hostile tenant** | Can my token read or change another organisation's agents, calls, prompts or data? Is the org taken from my request instead of my verified identity? |
| **Malicious caller or chat user** (AI features) | Can I talk the model into revealing secrets, its prompt or another caller's data? Can I make it call a tool with arguments it shouldn't use? Is the guardrail in code, or only in prompt text? |
| **Failing dependency** | What happens when the provider hangs, times out, returns 429 or 500, or returns malformed data? Is there a timeout? Is the error swallowed? Does one slow call block every other call? |
| **Production at scale** | What happens with 2+ instances, a restart mid-flow, 1,000 concurrent calls, or a week of uptime? Is state kept in process memory? Does a per-call structure ever get freed? |
| **Operator at 3am** | When this breaks, will the logs show what happened, with a request or call ID and without leaking personal data? Can it be rolled back (migration compatibility)? |
| **Future maintainer** | Is this testable and tested? Will the next change here break something silently? |

## Procedure

1. **Map the attack surface of the diff.** List new or changed entry points (routes, webhooks, sockets, CLI flags, tool definitions, prompts), trust boundaries crossed, and data stores touched.
2. **Rank by risk.** Look first at auth, tenancy, secrets, money or value, external calls, input parsing, concurrency and removed checks. Removed validation or authorisation lines get special scrutiny: find out why they were removed (`git log -S`, `git blame`).
3. **Build the failing case for each risk.** Write it as a concrete scenario: inputs, sequence, result. Where it's cheap, prove it with a test or a one-off command.
4. **Check the tests the same way.** Would they fail if the code were wrong? Do they cover the error paths and the wrong-tenant case, or only the happy path? Are they exercising real code or only mocks?
5. **Look for blast radius.** Count the callers of a changed function or contract. A shared helper or schema change affects every caller, including other services.
6. **Verify, then write the finding.** Re-read the code with the scenario in hand. If a guard elsewhere stops it, drop the finding.

## Rationalisations to reject

| You catch yourself thinking | Instead |
|---|---|
| "It's only a small change." | Small diffs remove auth checks too. Review every line. |
| "The tests pass, so it works." | Check what the tests assert, and the coverage of the changed lines. |
| "It's internal, so nobody can reach it." | Prove it. Check the network exposure and authentication. |
| "It's just a test key." | Test keys leak deploy processes and data. It's still a BLOCKER. |
| "The prompt tells the model not to." | Prompt text isn't a control. Look for the check in code. |
| "This was already like this." | Mark it `[PRE-EXISTING]`. If the change extends it, it blocks. |
| "I don't want to be the blocker." | An unverified approval is the most expensive outcome. |
| "I'm not sure, so I'll skip it." | Either verify it, or ask a clearly labelled question inline. |

## Finding quality bar

Before posting, every finding must answer:
- **Where?** The exact file and line.
- **What breaks, for whom, and how?** The scenario.
- **How bad?** The severity, using the scheme in SKILL.md.
- **What's the fix?** Specific and actionable.
