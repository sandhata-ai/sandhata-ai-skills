# Sources

All the text and code here is original. These were read for ideas and facts, in December 2026.

| Source | Licence | Used for |
|---|---|---|
| [Terraform documentation](https://developer.hashicorp.com/terraform/language) 1.17: Cloud Storage backend, plan, JSON format, sensitive data, `import` and `removed`, lifecycle, tests, mocks | Not checked | State, plans, tests |
| [Google provider](https://github.com/hashicorp/terraform-provider-google) 8.12, documentation and schema | MPL-2.0 | Resources and arguments |
| [Cloud Run documentation](https://docs.cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration): traffic, health checks, secrets, identity, jobs, deploying, known issues. Cloud Monitoring's list of metrics. Cloud Storage's default access | Not checked | Behaviour and limits |
| The installed Google Cloud CLI 595 | Not checked | `--no-traffic`, what `--tag` does to the revision's name, and how `jobs execute --wait` fails: read in its source |
| [GitHub: OpenID Connect in Google Cloud](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-google-cloud-platform) and [environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments) | Not checked | Sign-in, approvals and what each plan offers |
| [google-github-actions/auth](https://github.com/google-github-actions/auth) 3.1 | Not checked | Sign-in |

[HashiCorp's agent skills](https://github.com/hashicorp/agent-skills) (MPL-2.0) are worth a look for Terraform style and module tests. Nothing was taken from them.

The rules on who owns which setting, approvals and going back come from how Sandhata's own projects work.

## Checked by running

On Terraform 1.17.3 with the Google provider 8.12, **without a cloud project**:

- Both Terraform templates validate, and give a plan. The tests of the service module pass with a mocked provider.
- With the real provider and a local stand-in for Cloud Run: after a deploy by the pipeline, a second plan is empty, and a changed setting is sent without a revision name. A plan that waited while somebody deployed would send the old image back, and `check_plan.py --same-as` refuses it.
- With a stand-in for Cloud Storage: an account that only reads can't start with an empty bucket. After one `terraform init` by a person, it can plan. And `gcloud storage cp` needs to read as well as create.
- Terraform refuses a saved plan after the state has changed.
- A write-only secret value is neither in the plan nor in its JSON. An ordinary one is.
- `check_plan.py`: 32 dangerous changes found, 16 ordinary ones accepted, in unit tests. On a real plan with planted dangers it found all of them. On the bootstrap it stops at the strong roles of the apply account and at the access policies of the two buckets: they're meant.
- `deploy.py`: 24 tests with stand-ins for `gcloud`, Cloud Monitoring and the service: a failed migration, a revision that doesn't start or isn't healthy, errors that only the new revision gives, a cancelled job as a GitHub runner cancels it, and going back.
- The workflows pass `actionlint`, and `zizmor` finds nothing above low.

**Not checked by running:** anything on real Google Cloud or GitHub. That's the sign-in and its conditions, the roles (whether they're enough, and no more), the bootstrap in a new project, that production is still planned and applied when staging's apply is skipped, the real answers of Cloud Monitoring, that Cloud Run accepts what Terraform sends after a deploy, a real deploy, the clean-up step after a cancelled job, Cloud Build, and restoring a backup. Other clouds are named from general knowledge.
