# One service on Cloud Run, with its own identity and an optional job for database migrations.
#
# Who owns what: Terraform owns the service, its settings, identity and access. The pipeline
# (scripts/deploy.py) owns the image and the traffic, which are ignored here. After the first deploy by
# the pipeline, a setting that is changed here waits in a revision without traffic, and goes live with
# the next deploy, through the same checks as new code. Before that deploy, it goes live at once.
#
# "Ignored" means that Terraform sends back the image and traffic that it saw when it planned. A plan
# that waited while somebody deployed would undo that deploy: compare first (check_plan.py --same-as).

terraform {
  required_version = ">= 1.11"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.12"
    }
  }
}

locals {
  jobs = var.migration == null ? {} : { migrate = var.migration }
}

# Its own account, with only what this service needs. The default one can often edit the whole project.
resource "google_service_account" "runtime" {
  project      = var.project_id
  account_id   = "${var.name}-run"
  display_name = "${var.name} on Cloud Run"
}

resource "google_secret_manager_secret_iam_member" "runtime" {
  for_each = toset([for s in values(var.secrets) : s.name])

  project   = var.project_id
  secret_id = each.value
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.runtime.member
}

# The pipeline may start revisions as this account, and as no other.
resource "google_service_account_iam_member" "deployer" {
  service_account_id = google_service_account.runtime.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${var.deployer_email}"
}

resource "google_cloud_run_v2_service" "service" {
  project             = var.project_id
  name                = var.name
  location            = var.region
  ingress             = var.ingress
  deletion_protection = true

  template {
    service_account                  = google_service_account.runtime.email
    timeout                          = "${var.timeout_seconds}s"
    max_instance_request_concurrency = var.concurrency

    scaling {
      min_instance_count = var.min_instances
      max_instance_count = var.max_instances
    }

    containers {
      image = var.first_image

      ports {
        container_port = var.port
      }

      resources {
        limits = {
          cpu    = var.cpu
          memory = var.memory
        }
      }

      dynamic "env" {
        for_each = var.env
        content {
          name  = env.key
          value = env.value
        }
      }

      dynamic "env" {
        for_each = var.secrets
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = env.value.name
              version = env.value.version
            }
          }
        }
      }

      # A revision that never answers here never gets traffic. It checks what the service can't start
      # without. A liveness probe must not check the database: an outage there would restart everything.
      startup_probe {
        period_seconds    = 5
        timeout_seconds   = 3
        failure_threshold = 24
        http_get {
          path = var.health_path
        }
      }
    }
  }

  lifecycle {
    ignore_changes = [
      template[0].containers[0].image,
      template[0].labels, # gcloud marks each deploy with one
      traffic,
      client,
      client_version,
    ]
  }

  depends_on = [google_secret_manager_secret_iam_member.runtime]
}

resource "google_cloud_run_v2_service_iam_member" "callers" {
  for_each = var.callers

  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.service.name
  role     = "roles/run.invoker"
  member   = each.value
}

# Runs the migrations of the image that is about to be deployed, as an account of its own: the owner of
# the tables, which the service is not.
resource "google_service_account" "job" {
  for_each = local.jobs

  project      = var.project_id
  account_id   = "${var.name}-${each.key}"
  display_name = "${var.name} ${each.key} job"
}

resource "google_secret_manager_secret_iam_member" "job" {
  for_each = var.migration == null ? {} : var.migration.secrets

  project   = var.project_id
  secret_id = each.value.name
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.job["migrate"].member
}

resource "google_service_account_iam_member" "job_deployer" {
  for_each = local.jobs

  service_account_id = google_service_account.job[each.key].name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${var.deployer_email}"
}

resource "google_cloud_run_v2_job" "job" {
  for_each = local.jobs

  project             = var.project_id
  name                = "${var.name}-${each.key}"
  location            = var.region
  deletion_protection = true

  template {
    template {
      service_account = google_service_account.job[each.key].email
      timeout         = "${each.value.timeout_seconds}s"
      max_retries     = 0 # look at a failed migration before running it again

      containers {
        image   = var.first_image
        command = each.value.command

        dynamic "env" {
          for_each = each.value.env
          content {
            name  = env.key
            value = env.value
          }
        }

        dynamic "env" {
          for_each = each.value.secrets
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = env.value.name
                version = env.value.version
              }
            }
          }
        }
      }
    }
  }

  lifecycle {
    ignore_changes = [
      template[0].template[0].containers[0].image,
      template[0].labels,
      client,
      client_version,
    ]
  }

  depends_on = [google_secret_manager_secret_iam_member.job]
}

output "service" {
  value = google_cloud_run_v2_service.service.name
}

output "url" {
  value = google_cloud_run_v2_service.service.uri
}

output "runtime_account" {
  description = "Give this account access to what the service uses, on each resource and not on the project."
  value       = google_service_account.runtime.email
}
