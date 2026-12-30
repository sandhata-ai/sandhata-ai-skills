# The pipeline

## A release

1. **Image:** built once, scanned, pushed, known by its digest (`sandhata-docker-build`).
2. **Infrastructure,** if the release needs something new: applied before the code that uses it. What's no longer needed goes in a later release.
3. **Staging:** migrate, deploy, check, and run the short end-to-end tests (`sandhata-test-automation`).
4. **Approval** by somebody other than the author, who sees what changes: the digest, the commits since the last release, the migrations, and the way back.
5. **Production:** the same digest, the same script.
6. **Watch** errors and response times for as long as was agreed. Then record the version, the time and the approver.

One deploy at a time in each environment, and never cancel a running one to start the next. If somebody cancels it by hand:

- GitHub signals only the step's shell, and kills everything about 10 seconds later. So start the script with `exec`. The step after it brings the traffic back if the script didn't get that far.
- The migration job goes on running in Cloud Run. Look at it before you deploy again.
- **Check the traffic afterwards.**

## What is checked at each step

- **The errors of the new revision,** from Cloud Monitoring: which part of its requests ended in a 5xx. The numbers are about three minutes late, so a step has to last longer than that (`--pause`, five minutes by default).
- **If no request reached the new revision, the script goes back.** Google doesn't count requests that no instance took, for example because none could start, so silence may be a complete failure.
- For a service or an environment with few users, send requests yourself: `--check` runs any command, such as a short end-to-end test. Or accept the silence with `--allow-no-requests` (the variable `QUIET` in the workflow). Then only the startup probe, the tag and the public address protect you.
- It doesn't see wrong answers with status 200, or slow ones. Watch those yourself, or with `--check`.
- The public address (`--public-url`) only shows that users can get through. While traffic is split, either revision may answer.

| Service | How to check the revision before it gets traffic |
|---|---|
| Open to the internet | By itself, at the address of its tag |
| Internal, or behind a load balancer with the default address off | Not possible from a GitHub runner, and the script says so. The startup probe and the errors have to do. From a runner inside the network: `--tag-check always` |
| Asks for a login | Let the sign-in action make an identity token (`token_format: id_token`, the service's address as `id_token_audience`), put it into `IDENTITY_TOKEN`, and make the deploy account a caller. It's valid for 10 minutes at most, so a long migration needs a job of its own before it. Leave `PUBLIC_URL` empty: the token would run out between the steps |

## Sign-in without keys

`assets/terraform/bootstrap/` sets this up. A job proves to Google who it is with a token from GitHub, and becomes a service account for a short time.

- **A condition on the provider is essential.** GitHub signs tokens for every repository in the world. Check the repository's **number**: a name can be taken over after a rename.
- **Tie each account to a GitHub environment.** The production account can then only be used by a job that went through production's approval.
- Three accounts, with different rights:

| Account | GitHub environment | May |
|---|---|---|
| plan | `production-plan`, no approval | Read settings and the state. It runs code from pull requests |
| apply | `production-infra`, approval | Change the infrastructure, and hand out roles |
| deploy | `production`, approval | Update services and jobs, and read the monitoring |

- **The plan account can read the state, and so any secret in it.** Everybody who can push a branch can use it. That's one more reason to keep secret values out of the state.
- **Images in another project:** the deploy account *and* Cloud Run's own account in the target project have to be able to read the repository. Set `image_repository` in the bootstrap.
- The apply account can give itself any role. The approval is what protects it.
- `id-token: write` only in the jobs that sign in. Pin actions to a commit, and give no sign-in to pull requests from forks.

## Approvals that hold

- Set for the environment: required reviewers, no approval of one's own deploy, only the main branch or release tags, and **no bypass for administrators**.
- **GitHub offers required reviewers for private repositories only on Enterprise.** On Free, Pro and Team the setting is missing, and the job simply runs. Test it: start a deploy and see whether it waits. Without it:
  - let Cloud Build deploy, from a trigger with `approval_required`, and give the approver role to named people, or
  - let production deploy only from a tag that a ruleset lets few people create. That limits who starts a deploy, but nobody else has to agree.
- Whoever may change the workflow can remove the approval. Protect `.github/` and `infra/` with code owners and a required review.
- Anybody with the editor or owner role on the project can go round all of this. Give people viewer rights, and a documented, recorded way to more in an emergency.

## Applying Terraform

- **Approve a plan, not a commit.** Plan on main, keep the plan file, wait for the approval, and apply that file. A new plan at apply time may contain something that nobody saw.
- The file holds secrets in clear text. Keep it in a private bucket that deletes it after a few days, never as a workflow artifact. The workflow here also checks its checksum, because pull requests can write into the same bucket.
- **Plan again just before the apply, and compare.** If somebody has deployed since, the old plan would bring the old image back. The workflow does this. A deploy that starts in the minute after the comparison can still collide: don't approve an apply while a deploy is running.
- If it's refused as out of date, run the workflow again, and read the new plan.
- Don't cancel an apply. It leaves a lock and half a change.

## Cloud Build instead of GitHub Actions

The same rules: a trigger per environment, its own service account for each and not the default one, `approval_required` on production, and the image by digest. `check_plan.py` and `deploy.py` run in any step that has Python and `gcloud`. Steps stop at the first failure, but a step of several shell lines needs `set -euo pipefail`.

## Other clouds

The rules stay the same, and the names change. AWS: an OIDC provider with a condition on `sub`, ECS or App Runner with gradual deployment, Secrets Manager, state in S3 with locking. Azure: federated credentials, Container Apps with revisions and traffic shares, Key Vault. Look up the present names and limits before you write it.
