---
name: sandhata-cloud-deploy
description: >-
  Sandhata's standard for cloud infrastructure and deployment: Terraform and
  Google Cloud Run, environments, approvals, rollback, and cloud secrets and
  permissions. Use when working on, or answering any question about, Terraform
  (.tf files, a plan, state, drift, import) or a deploy: setting up or changing
  an environment, a Cloud Run service or job, its settings, scaling or health
  checks; how a release reaches production, who approves it, or moving traffic
  in steps; adding or rotating a secret or API key of a service; a service
  account, a role, or CI sign-in to the cloud; when a deploy fails, a release broke production, or it has to be rolled back; or backup and restore.
  Load it before reading the code or answering, also for a small change or quick
  question, and before any command that changes a cloud project. Not for
  building or scanning images (use sandhata-docker-build), CI minutes (use
  sandhata-ci-efficiency), the migrations themselves (use
  sandhata-db-migrations), or PR review (use sandhata-code-review).
model: opus
effort: high
metadata:
  owner: ai-practice
  version: 0.1.0
  status: draft
  model-tier: advanced
  adoption: optional
---

# Cloud infrastructure and deployment

**The rule:** what runs in production is what was tested, what is applied is what was approved, and going back is one command that somebody has tried.

## Model

This skill's tier is **advanced** (`docs/model-policy.md` in the skills repo): Claude Opus or Fable, or the organisation's most capable OpenAI model. Claude Code switches by itself. On a lower-tier model, say so at the start, recommend switching, and carry on only if the user agrees or the change is as small as one plain setting of one service.

## Rule zero: the repository wins

Find out how the repo does this today: the tool, the folders, where the state is, what deploys (GitHub Actions, Cloud Build, by hand), who approves, and **which settings belong to Terraform and which to the pipeline**. Use what's there. The rules hold for any cloud; the templates are for Terraform, Google Cloud Run and GitHub Actions. Don't bring in a second tool or a second way to deploy. If the present way is unsafe, say so and propose the change by itself.

## Never change a real environment on your own

Write the change, check it, and show the plan. **Don't run `apply`, `destroy`, `import`, `state rm`, `state mv`, `force-unlock`, a deploy, a traffic change, or any command that changes a cloud project, unless the user asked for that action in that environment.** "Fix the deploy" isn't that. "Deploy this to staging" is, and doesn't cover production.

- Before any command, print the project and the account that you're signed in to. A shell keeps the last project, which may be production.
- Reading is fine if the user asked about that environment. State, plans, logs and service settings can hold secrets and personal data: don't paste them into an issue, a PR or an AI tool, and never read a secret's value.
- `terraform plan` runs the providers and data sources of the code. Don't plan code from a stranger.
- Refused by a permission? Say which one is missing. Don't look for another login.

## Rules

1. **Everything through code.** A change made by hand is undone by the next apply, or surprises it. In an emergency, change it by hand if you must, and put it into code the same day.
2. **Read the whole plan,** and apply exactly that plan. Just before, check that nothing has moved since: an old plan undoes a deploy that came after it. The words to stop at: `destroy`, `must be replaced`, `forces replacement`. For a database, a bucket, a secret or an address, a replacement is a loss.
3. **One owner for each setting.** Usually Terraform owns the service, its settings and its access, and the pipeline owns the image and the traffic. Write it down, and make Terraform ignore what the pipeline owns. Otherwise an apply rolls back a deploy, or a deploy wipes a setting.
4. **Each environment has its own project, state and accounts,** from the same module. Nothing in staging can reach production's data.
5. **State is a secret.** Keep it in a private, versioned bucket with locking, never in git. Plans too: they hold the same values in clear text, so don't upload one as a build artifact.
6. **Build once.** Staging and production run the same image, named by digest. Never rebuild for production.
7. **No long-lived cloud keys,** not in CI and not on laptops. CI signs in with workload identity, tied to this repository's *number* and the GitHub environment.
8. **Each service runs as its own account,** with roles on the single resource it needs. Not the default account, not `editor`, not a project-wide role where one on a bucket or a secret will do.
9. **Secrets live in Secret Manager,** never in code, variables, plans or the image. Services name a fixed version, not `latest`. Rotating one is a deploy, and the old version stays on until no revision that you'd go back to uses it.
10. **Migrate, then deploy, then move traffic.** A failed migration stops the deploy. The new revision starts without traffic and then gets it in steps. At each step, look at the errors **of the new revision**: at 10% of the traffic, the public address is nearly always answered by the old one. If a check fails, all traffic goes back.
11. **Production needs somebody else's approval,** and the system enforces it. Check that it really does: on some GitHub plans, required reviewers don't exist for private repositories (`references/pipeline.md`).
12. **Going back is tried before it's needed.** Rolling back moves traffic to the old revision. It doesn't rebuild, and it doesn't touch the database.
13. **Private until somebody decides otherwise.** Public access, open firewall rules and public buckets are decisions with a name and a reason.
14. **A limit on everything that scales,** and a budget alert. The highest number of instances × the connection pool has to fit the database, twice over during a deploy.

## Workflow

1. **Find out what's there** (rule zero), and which environments the change touches.
2. **Say what could be lost or exposed:** data, an address that others rely on, access, money, downtime. If something with data is replaced, stop and plan the move first.
3. **Make the change** in the module, and try it in the lowest environment first. Rename with a `moved` block, take over with `import`, let go with `removed` (`references/terraform.md`).
4. **Check without the cloud:** `terraform fmt`, `validate`, `terraform test` with a mocked provider.
5. **Plan, and read it.** Explain each change in the PR, above all each deletion. Run `check_plan.py`.
6. **Write down the way back,** and what to watch: the errors, the response times, and how long.
7. **Apply and deploy through the pipeline,** environment by environment. Afterwards check that a second plan is empty.

**When production is broken since a release: go back first, then look for the cause.** Read `references/rollback-and-recovery.md`.

## Templates

Copy these into the repository, and change the lines marked `ADAPT`.

| File | Copy to | What it does |
|---|---|---|
| `assets/terraform/bootstrap/` | `infra/bootstrap/` | Buckets for state and plans, and CI sign-in without keys. Run once per project, by a person, who then runs `terraform init` once in each environment |
| `assets/terraform/cloud-run-service/` | `infra/modules/` | A private service with its own account, fixed secret versions, a health check and a migration job. With tests |
| `assets/scripts/check_plan.py` | `scripts/` | Stops a plan that deletes, opens or unprotects something nobody approved, and an approved plan that is out of date |
| `assets/scripts/deploy.py` | `scripts/` | Migrates, starts without traffic, moves traffic in steps, watches the new revision's errors, and goes back by itself |
| `assets/workflows/terraform.yml`, `terraform-one.yml` | `.github/workflows/` | Plans on PRs, and applies on main the very plan that was approved: staging, then production |
| `assets/workflows/deploy.yml`, `deploy-one.yml` | `.github/workflows/` | One digest to staging, then after approval to production |

`references/sources.md` says what was run and what wasn't. **The templates haven't been run against a real Google Cloud project:** try them in a test project first.

## Definition of done

- [ ] The plan was read, and the PR explains every deletion, replacement and new access.
- [ ] `fmt`, `validate`, the module's tests and `check_plan.py` pass.
- [ ] Nothing secret is in code, variables, logs or the PR. No new key, no new project-wide role.
- [ ] It ran in a lower environment first, with the same image or the same module.
- [ ] The way back is written down, with the exact command, and was tried in a lower environment.
- [ ] Somebody other than the author approved production.
- [ ] After the apply, a second plan shows no changes. After the deploy, the new revision has all the traffic, and errors and response times are as before.
- [ ] The documentation says which version runs where, and who owns which setting.

## Output contract

For a change: what changes in which environment, what the plan says (deletions first), what you ran and its result, the order of the steps, and the way back. For a question: the answer first, then the risk. For an incident: the command that stops the harm first, and then the cause. Say clearly what you only read or validated and didn't run in the cloud.

## References (read when needed)

- `references/terraform.md`: state, layout, reading a plan, moving and importing, drift, secrets, tests
- `references/cloud-run.md`: revisions and traffic, health checks, scaling, secrets, access, jobs
- `references/pipeline.md`: sign-in, environments, approvals, order of a release, Cloud Build
- `references/rollback-and-recovery.md`: going back, a broken apply, backup and restore
- `references/sources.md`: where the rules come from, and what was checked by running it
