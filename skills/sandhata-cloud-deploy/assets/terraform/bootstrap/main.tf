# Run once per environment, by a person with rights in that environment's own Google Cloud project.
# It creates what the pipeline needs before it can exist: the bucket for the state, and sign-in from
# GitHub Actions without keys.
#
#   terraform init && terraform apply    # state in a local file
#   then add the backend block below, and run `terraform init -migrate-state`
#   then run `terraform init` once in this environment's own folder, such as infra/envs/production.
#   That writes the first, empty state. The pipeline's plan can't: its account only reads.

terraform {
  required_version = ">= 1.11"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.12"
    }
  }

  # backend "gcs" {
  #   bucket = "<project>-terraform-state"
  #   prefix = "bootstrap"
  # }
}

variable "project_id" {
  description = "The project of this environment. Each environment has its own."
  type        = string
}

variable "region" {
  type = string
}

variable "environment" {
  description = "Prefix of the GitHub environments that may sign in, such as \"staging\" or \"production\"."
  type        = string
}

variable "github_repository_id" {
  description = "The number from `gh api repos/OWNER/REPO --jq .id`. A name can be taken over after a rename; the number can't."
  type        = string

  validation {
    condition     = can(regex("^[0-9]+$", var.github_repository_id))
    error_message = "Use the repository's number, not its name."
  }
}

variable "state_admins" {
  description = "People who may read and repair the state, such as [\"user:…\"]. Include whoever runs this, and nobody without need: it holds secrets."
  type        = set(string)

  validation {
    condition     = length(var.state_admins) > 0
    error_message = "Name at least one person, or nobody can repair the state."
  }
}

variable "image_repository" {
  description = "Where the images are, if that's another project. All environments pull the same image, so they need one repository. Whoever runs this needs the right to give access to it."
  type        = object({ project = string, location = string, name = string })
  default     = null
}

variable "plan_roles" {
  description = "ADAPT: what a plan has to read. Not roles/viewer: that can also read the files in most buckets."
  type        = set(string)
  default = [
    "roles/artifactregistry.reader",
    "roles/iam.securityReviewer",
    "roles/run.viewer",
    "roles/secretmanager.viewer", # names and versions, not values
  ]
}

variable "apply_roles" {
  description = "ADAPT: what Terraform needs to manage this project, and no more. Not owner or editor."
  type        = set(string)
  default = [
    "roles/artifactregistry.admin",
    "roles/iam.serviceAccountAdmin",
    "roles/iam.serviceAccountUser",
    "roles/resourcemanager.projectIamAdmin", # can hand out any role: only for the approved job
    "roles/run.admin",
    "roles/secretmanager.admin",
  ]
}

provider "google" {
  project = var.project_id
  region  = var.region
}

locals {
  apis = [
    "artifactregistry.googleapis.com",
    "cloudresourcemanager.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "monitoring.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "sts.googleapis.com",
  ]

  # GitHub environment => the account that a job in it becomes. Only `<environment>-plan` runs without
  # approval, so its account can't change anything.
  identities = {
    plan   = "${var.environment}-plan"
    apply  = "${var.environment}-infra"
    deploy = var.environment
  }

  roles = merge(
    { for role in var.plan_roles : "plan ${role}" => { who = "plan", role = role } },
    { for role in var.apply_roles : "apply ${role}" => { who = "apply", role = role } },
    { for role in ["roles/run.developer", "roles/artifactregistry.reader", "roles/monitoring.viewer"] : "deploy ${role}" => { who = "deploy", role = role } },
  )
}

resource "google_project_service" "api" {
  for_each           = toset(local.apis)
  service            = each.value
  disable_on_destroy = false
}

# --- State. Whoever can read it can read every secret value that ever passed through Terraform.

resource "google_storage_bucket" "state" {
  name                        = "${var.project_id}-terraform-state"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  versioning {
    enabled = true # an earlier version is the way back from a damaged state
  }

  lifecycle {
    prevent_destroy = true
  }
}

# Plans that wait for approval. They hold the same secrets as the state.
resource "google_storage_bucket" "plans" {
  name                        = "${var.project_id}-terraform-plans"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  lifecycle_rule {
    condition {
      age = 7
    }
    action {
      type = "Delete"
    }
  }
}

# The whole list of who has access. Google gives every viewer and editor of the project access to a new
# bucket, and only a complete policy takes that away. Not even an owner has access then, unless named in
# state_admins. The way back in: an owner gives themselves roles/storage.admin on the project.
data "google_iam_policy" "bucket" {
  for_each = {
    state = { "roles/storage.objectViewer" = ["plan"], "roles/storage.objectAdmin" = ["apply"] }
    # `gcloud storage cp` looks at the target first, so writing needs the right to read as well. Code in a
    # pull request can therefore read plans that wait. It can read the state anyway.
    plans = { "roles/storage.objectCreator" = ["plan"], "roles/storage.objectViewer" = ["plan", "apply"] }
  }

  binding {
    role    = "roles/storage.admin"
    members = var.state_admins
  }

  dynamic "binding" {
    for_each = each.value
    content {
      role    = binding.key
      members = [for who in binding.value : google_service_account.ci[who].member]
    }
  }
}

resource "google_storage_bucket_iam_policy" "state" {
  bucket      = google_storage_bucket.state.name
  policy_data = data.google_iam_policy.bucket["state"].policy_data
}

resource "google_storage_bucket_iam_policy" "plans" {
  bucket      = google_storage_bucket.plans.name
  policy_data = data.google_iam_policy.bucket["plans"].policy_data
}

# --- Images from another project: both the deploy account and Cloud Run itself have to read them.

data "google_project" "this" {
  project_id = var.project_id
  depends_on = [google_project_service.api]
}

resource "google_artifact_registry_repository_iam_member" "images" {
  for_each = var.image_repository == null ? {} : {
    deploy    = google_service_account.ci["deploy"].member
    cloud_run = "serviceAccount:service-${data.google_project.this.number}@serverless-robot-prod.iam.gserviceaccount.com"
  }

  project    = var.image_repository.project
  location   = var.image_repository.location
  repository = var.image_repository.name
  role       = "roles/artifactregistry.reader"
  member     = each.value
}

# --- Sign-in from GitHub Actions. No key exists, so none can leak.

resource "google_service_account" "ci" {
  for_each     = local.identities
  account_id   = "ci-${each.key}"
  display_name = "GitHub Actions, environment ${each.value}"
  depends_on   = [google_project_service.api]
}

resource "google_project_iam_member" "ci" {
  for_each = local.roles
  project  = var.project_id
  role     = each.value.role
  member   = google_service_account.ci[each.value.who].member
}

resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github"
  depends_on                = [google_project_service.api]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github"

  attribute_mapping = {
    "google.subject"        = "assertion.sub"
    "attribute.environment" = "assertion.environment"
  }

  # Without this, any repository on GitHub could sign in. A job outside an environment has no such
  # claim, and is refused as well.
  attribute_condition = join(" && ", [
    "assertion.repository_id == '${var.github_repository_id}'",
    "assertion.environment in ['${join("', '", values(local.identities))}']",
  ])

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account_iam_member" "github" {
  for_each           = local.identities
  service_account_id = google_service_account.ci[each.key].name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.environment/${each.value}"
}

output "github_variables" {
  description = "Set these as variables (not secrets) of the three GitHub environments."
  value = {
    WORKLOAD_IDENTITY_PROVIDER = google_iam_workload_identity_pool_provider.github.name
    SERVICE_ACCOUNT            = { for key, name in local.identities : name => google_service_account.ci[key].email }
    STATE_BUCKET               = google_storage_bucket.state.name
    PLANS_BUCKET               = google_storage_bucket.plans.name
  }
}
