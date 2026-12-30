# Run with `terraform test`. It needs no Google Cloud project and no login.

mock_provider "google" {
  mock_resource "google_service_account" {
    defaults = {
      name   = "projects/example/serviceAccounts/x@example.iam.gserviceaccount.com"
      email  = "x@example.iam.gserviceaccount.com"
      member = "serviceAccount:x@example.iam.gserviceaccount.com"
    }
  }
}

variables {
  project_id     = "example"
  region         = "europe-west1"
  name           = "example-api"
  deployer_email = "ci-deploy@example.iam.gserviceaccount.com"
  first_image    = "example.invalid/api@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  max_instances  = 5
  env            = { LOG_LEVEL = "info" }
  secrets        = { DB_PASSWORD = { name = "api-db-password", version = "3" } }
}

run "private_by_default" {
  assert {
    condition     = google_cloud_run_v2_service.service.ingress == "INGRESS_TRAFFIC_INTERNAL_ONLY"
    error_message = "The service must not be reachable from the internet by default."
  }

  assert {
    condition     = length(google_cloud_run_v2_service_iam_member.callers) == 0
    error_message = "Nobody may call the service by default."
  }

  assert {
    condition     = google_cloud_run_v2_service.service.deletion_protection
    error_message = "The service must be protected from deletion."
  }

  assert {
    condition     = google_cloud_run_v2_service.service.template[0].service_account == google_service_account.runtime.email
    error_message = "The service must run as its own account."
  }

  assert {
    condition     = [for e in google_cloud_run_v2_service.service.template[0].containers[0].env : e.value_source[0].secret_key_ref[0].version if e.name == "DB_PASSWORD"] == ["3"]
    error_message = "The secret must be a reference to a fixed version."
  }

  assert {
    condition     = length(google_cloud_run_v2_job.job) == 0
    error_message = "Without `migration`, there is no job."
  }
}

run "migrations_run_as_another_account" {
  variables {
    migration = {
      command = ["alembic", "upgrade", "head"]
      secrets = { MIGRATION_DATABASE_URL = { name = "api-db-owner-url", version = "1" } }
    }
  }

  assert {
    condition     = google_service_account.job["migrate"].account_id != google_service_account.runtime.account_id
    error_message = "The migration job needs its own account."
  }

  assert {
    condition     = google_cloud_run_v2_job.job["migrate"].template[0].template[0].max_retries == 0
    error_message = "A failed migration must not run again by itself."
  }
}

run "refuses_a_secret_in_env" {
  command = plan
  variables {
    env = { STRIPE_API_KEY = "example" }
  }
  expect_failures = [var.env]
}

run "refuses_a_password_in_a_url" {
  command = plan
  variables {
    env = { QUEUE = "amqp://user:example@queue.invalid" }
  }
  expect_failures = [var.env]
}

run "accepts_names_that_only_sound_secret" {
  command = plan
  variables {
    env = { MAX_TOKENS = "4096", TOKEN_TTL_SECONDS = "60", API_URL = "https://api.invalid/a:b@c" }
  }
}

run "refuses_the_latest_version" {
  command = plan
  variables {
    secrets = { DB_PASSWORD = { name = "api-db-password", version = "latest" } }
  }
  expect_failures = [var.secrets]
}
