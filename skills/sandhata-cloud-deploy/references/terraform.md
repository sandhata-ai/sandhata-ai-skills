# Terraform

The same holds for OpenTofu, except where a version is named: check its own documentation then.

## Layout

```
infra/
  bootstrap/            # state bucket and CI sign-in, once per project
  modules/service/      # everything that the environments share
  envs/staging/main.tf  # one call of the module, its own state
  envs/production/main.tf
```

- **A folder per environment, not a workspace.** Workspaces share a backend and its access, and the wrong one is selected without a sign.
- The environments differ only in the values that they pass in. If staging needs an `if`, make it a variable with a name.
- **Commit `.terraform.lock.hcl`** in each environment, pin Terraform and the providers, and let CI use `init -lockfile=readonly`. If people and CI use different systems, run `terraform providers lock` for each platform.
- Split the state when parts change at a different pace or need different rights, such as the network and the services. Not for tidiness: every split needs a way to pass values.

## State

- It holds every attribute of every resource, **secrets included**, whatever is marked `sensitive`. Whoever can read it can read those.
- The bucket: private, versioned, access only for the CI accounts and a few named people. **In Google Cloud, everybody who may view the project can read a new bucket,** until you replace its whole access policy, as the bootstrap does. The Google Cloud Storage backend locks by itself.
- **Never edit it by hand.** Before `state mv` or `state rm`, take a copy (`terraform state pull > backup`, outside the repository). Prefer the blocks below: they go through a plan and a review.
- **`force-unlock` only when you know who held the lock,** and that they've stopped. Otherwise two applies write at once.

## Reading a plan

Read the summary line last. Look first for:

| In the plan | It means |
|---|---|
| `must be replaced`, `# forces replacement` | Deleted and made again. The marked attribute says why |
| `will be destroyed` | Often a renamed resource or a changed `for_each` key. Add a `moved` block |
| `(known after apply)` on something that others use | They may be replaced as well |
| `Objects have changed outside of Terraform` | Somebody changed it by hand, and this apply may undo that. Find out who and why |
| A long list from a small edit | A provider update, or the wrong environment. Stop |

- **`count` with a list:** taking out the first element shifts all the others. Use `for_each` with names.
- `prevent_destroy` stops a plan that would delete the resource, **but not if you delete the block itself.** `deletion_protection` in the provider holds in that case too, because the last applied value counts. Use both for anything with data.
- Apply the saved plan (`plan -out`, then `apply FILE`). Terraform refuses it if the *state* has changed since. **It doesn't notice a deploy or a change by hand,** because they don't touch the state. The provider sends the whole service, with the image and the traffic as they were when it planned, `ignore_changes` or not. So plan again just before the apply, and compare (`check_plan.py --same-as`).
- Not `-target`, except to repair something: it leaves the rest unchecked.

## Moving, taking over, letting go

```hcl
moved {                       # renamed: no deletion
  from = google_storage_bucket.files
  to   = google_storage_bucket.uploads
}

import {                      # exists already, was made by hand
  to = google_storage_bucket.uploads
  id = "example-uploads"
}

removed {                     # goes on living, without Terraform
  from = google_storage_bucket.old
  lifecycle { destroy = false }
}
```

After an import, change the code until the plan is empty. Only then change the resource. Importing first and "correcting" in the same apply changes something that you haven't understood yet.

## Drift

- Run a plan on a schedule and report differences. `terraform plan -detailed-exitcode` gives 2 if there are any.
- For each: put it into code, or let the apply undo it. Ask whoever made it before you undo it.
- `ignore_changes` is for settings that something else owns, each with a comment that names the owner. Not to silence a plan.

## Secrets

- **Terraform makes the secret, not its value.** Somebody with the right adds the value in Secret Manager. Services refer to its name and version number.
- If Terraform has to set a value, use a write-only argument (`secret_data_wo`, with its `_version`; Terraform 1.11). It's in neither the state nor the plan. `sensitive = true` only hides it on the screen.
- A generated password (`random_password`) is in the state. Use an `ephemeral` resource with a write-only argument.
- A secret that was in the state, a plan or a log counts as leaked. Replace it: older versions of the state stay in the bucket.

## Tests

- `terraform test` with `mock_provider` runs without a login. Test what must never change by accident: private by default, its own account, protection from deletion, and that the variables refuse bad values.
- A mocked apply doesn't show that Google accepts the values. Only an apply in a test project does.
- `check_plan.py` reads the plan of the actual change. It knows Google Cloud and a short list of dangers; it's a net, not a review. A wider scanner, such as Trivy's configuration scan or Checkov, finds more, with more noise.

**Accepting a finding:** add the kind, the address and the reason to `approved-changes.txt` in the environment's folder, in the PR that needs it: `deleted google_storage_bucket.old  # empty, issue 12`. It covers only that kind of finding. On pull requests, the check refuses approvals that match nothing, so the next PR has to remove the old line.
