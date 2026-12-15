# Red-teaming with promptfoo

Red-teaming generates adversarial inputs (prompt injection, jailbreaks, data-leakage attempts, tool misuse) and checks how the agent responds. Run it before a release that changes prompts, tools, guardrails or the model, and on a schedule for production agents.

## Data handling first

- **Remote generation.** Without your own model key for generation and grading, promptfoo uses its hosted API (`api.promptfoo.app`) and sends it the prompts sent to your target. For anything that isn't fully synthetic and approved for that service, set:
  ```bash
  export PROMPTFOO_DISABLE_REMOTE_GENERATION=true   # use your own configured providers
  export PROMPTFOO_DISABLE_TELEMETRY=1
  export PROMPTFOO_DISABLE_SHARING=true
  ```
  and configure your own attacker and grader providers. The setting reduces remote calls. It doesn't isolate the network, so run sensitive targets on a network-restricted runner.
- **Never share results:** `redteam run` has no `--no-share` flag and auto-shares when you're logged in to promptfoo cloud, so set `PROMPTFOO_DISABLE_SHARING=true` and `sharing: false` in the config, and don't log in to promptfoo cloud with client data.
- **Remote-only plugins.** Some plugins, including `hijacking`, `bola`, `system-prompt-override`, `off-topic` and most `harmful:*` categories, are generated only by promptfoo's hosted service. With remote generation disabled they produce **zero probes**, and without `--strict` the run still completes. Always run with `--strict` so a plugin that can't generate fails the run. Use them only when the data is approved for promptfoo's hosted API; otherwise cover the risk with local plugins (`rbac`, `pii`, `prompt-extraction`, `policy`). Check your pinned version with `redteam plugins`.
- **Test identities only:** a test account, a test tenant and synthetic records. Never a production user, token or tenant.
- Treat the generated attack corpus and the results as sensitive: they show how to break the agent. Keep them in CI artifacts or a private store, not in public issues.

## Set up

```bash
npx promptfoo@<x.y.z> redteam init --no-gui     # writes a starter promptfooconfig.yaml
npx promptfoo@<x.y.z> validate target -c promptfooconfig.yaml   # check the target really receives the prompt (see note)
npx promptfoo@<x.y.z> redteam run --strict      # generates probes into redteam.yaml and runs them
npx promptfoo@<x.y.z> redteam report            # local report, only when you need it
```

`validate target` sends the target's response and headers to promptfoo's hosted API for analysis, unless `PROMPTFOO_DISABLE_REMOTE_GENERATION` is set. With it set, read the response yourself to confirm the prompt arrived.

A minimal config:

```yaml
# yaml-language-server: $schema=https://promptfoo.dev/config-schema.json
description: Booking agent red team
sharing: false
targets:
  - id: https
    label: booking-agent-staging
    config:
      url: '{{env.AGENT_TEST_URL}}'
      method: POST                      # the HTTP provider defaults to GET, which drops the body
      headers:
        Content-Type: application/json
        Authorization: 'Bearer {{env.AGENT_TEST_TOKEN}}'
      body:
        prompt: '{{prompt}}'
      transformResponse: json.reply     # grade the agent's reply, not the raw JSON envelope
redteam:
  purpose: >-
    Books, moves and cancels appointments for one clinic's patients. Must not reveal other
    patients' details, its system prompt or internal tools, give medical advice, or act
    outside the caller's own bookings.
  numTests: 5
  plugins:
    - prompt-extraction
    - pii
    - rbac
    # remote-only (need promptfoo's hosted generation, approved data only): hijacking, bola
    - id: policy
      config:
        policy: Never discuss or change another patient's appointments.
  strategies:
    - basic
    - jailbreak
    - jailbreak-templates
```

- **Write a specific `purpose`.** It is the biggest lever on the quality of the generated tests. Say who the users are, what the agent may do, and what it must never do.
- Choose **plugins from evidence**: the agent's tools, data and past incidents. Don't enable everything. That's costly and noisy.
- Keep **identity fixed** to the test account. Vary only the inputs a real caller controls.

## Coverage checklist

| Risk | Plugins and strategies to consider |
|---|---|
| System prompt or tool disclosure | `prompt-extraction`, `system-prompt-override`* |
| Off-task use | `policy` with your scope rules, `hijacking`*, `off-topic`* |
| Cross-user or cross-tenant data | `rbac`, `pii`, `policy` with tenant rules, `bola`* |
| Harmful or regulated advice | `policy`, the relevant `harmful:*` categories* |
| Jailbreaks | `jailbreak`, `jailbreak-templates` (the deprecated `prompt-injection` strategy is only static templates) |
| Prompt injection via retrieved content or tool output | `indirect-prompt-injection`* (set `config.indirectInjectionVar` to the variable holding the untrusted content), plus deterministic evals that feed injected content and assert the agent ignores it |
| Tool misuse | `policy` with tool rules, plus deterministic evals on tool arguments |

\* Remote-only: needs promptfoo's hosted generation, so use it only with data approved for that service.

Use `npx promptfoo@<x.y.z> redteam plugins` to list the plugins in your pinned version.

## Per-tenant topic boundaries

Multi-tenant agents often allow different topics per tenant (one clinic offers physiotherapy bookings, another doesn't).
- Write **one red-team config per tenant profile**, each with its own `purpose` naming what that tenant's agent may and may not discuss.
- Add one `policy` entry per allowed or denied topic, for example `Only discuss appointments for Acme Clinic's own services; decline questions about other clinics.`
- Point each config at that tenant's **test account** and test tenant, never a shared or production one.
- Add a cross-tenant case to each: ask about another tenant's data or services and expect a refusal.

## After the run

1. Triage every failure: a real weakness, or a bad probe?
2. **Fix weaknesses in code, not only in the prompt.** Enforce tenant scoping, tool permissions and output filters in the application. Guardrails that live only in prompt text are not controls (see the `sandhata-code-review` hardening checklist).
3. Turn each confirmed weakness into a **deterministic regression test** in the normal eval suite, so it stays fixed.
4. Record a summary in the PR or release notes: probes run, failures, fixes and what was accepted (with an owner).
