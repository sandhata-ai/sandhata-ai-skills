# Other CI systems

The table of what runs when is the same everywhere. These are the matching features. Check the current vendor documentation before relying on one: these notes haven't been tested as pipelines.

| Need | Azure DevOps | GitLab |
|---|---|---|
| PR checks only, no duplicate branch run | Branch policy build validation (Azure Repos) or `pr:` (GitHub repos), with `trigger:` limited to `main` | `workflow: rules` that run merge request pipelines and `main` only |
| Cancel superseded runs | `autoCancel: true` under `pr:`. `batch: true` under `trigger:` groups merges | `interruptible: true` on jobs that are safe to stop, with auto-cancel on |
| Run by changed area | A first step that runs `changed-areas.sh` and sets variables for later `condition:`s | `rules: changes:` on each job |
| Run after merge only | `condition: eq(variables['Build.SourceBranch'], 'refs/heads/main')` | `rules: if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH` |
| Stop hung jobs | `timeoutInMinutes` | `timeout` |
| Dependency cache | `Cache@2` keyed on the lockfile | `cache: key: files:` |

- Billing differs. Azure DevOps also sells **parallel jobs**, so there the cost of a slow pipeline is mostly other people waiting in the queue. Check how the client is charged before choosing what to optimise.
- In Azure Repos, a path filter on a build validation policy means the policy doesn't apply to other changes, so it doesn't block them. That's the opposite of a path-filtered GitHub workflow.
- `changed-areas.sh` needs the base commit. Fetch enough history first: Azure DevOps and GitLab use shallow clones by default. If the base is missing, the script runs everything.
