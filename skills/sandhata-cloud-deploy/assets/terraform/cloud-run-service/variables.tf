variable "project_id" {
  type = string
}

variable "region" {
  type = string
}

variable "name" {
  type = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,20}[a-z0-9]$", var.name))
    error_message = "Use 6 to 22 lower-case letters, digits and hyphens: accounts named after it allow 30."
  }
}

variable "deployer_email" {
  description = "The account that the deploy job signs in as (ci-deploy in the bootstrap)."
  type        = string
}

variable "first_image" {
  description = "Used only when the service is created, before the first deploy. It has to answer on the port and health path."
  type        = string
}

variable "env" {
  description = "Settings that anybody may read."
  type        = map(string)
  default     = {}

  validation {
    condition = alltrue([
      for name, value in var.env :
      !can(regex("(?i)(password|passwd|secret|token|credentials?|database_url|(api|private|secret|access|signing|encryption|stripe)_?key)$", name))
      && !can(regex("://[^/\\s:@]*:[^/\\s@]+@", value))
    ])
    error_message = "This looks like a secret. Put it in Secret Manager, and name it in `secrets`."
  }
}

variable "secrets" {
  description = "Environment variable => a secret in Secret Manager, with its version. Never the value."
  type        = map(object({ name = string, version = string }))
  default     = {}

  validation {
    condition     = alltrue([for s in values(var.secrets) : can(regex("^[1-9][0-9]*$", s.version))])
    error_message = "Name a version number. With \"latest\", a new value reaches instances at random, without a deploy and without a way back."
  }
}

variable "ingress" {
  type    = string
  default = "INGRESS_TRAFFIC_INTERNAL_ONLY"
}

variable "callers" {
  description = "Who may call the service, such as serviceAccount:… of another service. [\"allUsers\"] makes it public."
  type        = set(string)
  default     = []
}

variable "health_path" {
  description = "Not one that ends in z, such as /healthz: Google keeps some of those for itself."
  type        = string
  default     = "/ready"
}

variable "port" {
  type    = number
  default = 8080
}

variable "cpu" {
  type    = string
  default = "1"
}

variable "memory" {
  type    = string
  default = "512Mi"
}

variable "concurrency" {
  description = "Requests that one instance takes at the same time."
  type        = number
  default     = 80
}

variable "min_instances" {
  type    = number
  default = 0
}

variable "max_instances" {
  description = "A limit on cost, and on database connections: this number × the pool size must fit, twice over during a deploy."
  type        = number

  validation {
    condition     = var.max_instances >= 1 && var.max_instances <= 100
    error_message = "Choose 1 to 100. For more, check the quota and the database first."
  }
}

variable "timeout_seconds" {
  type    = number
  default = 60
}

variable "migration" {
  description = "Command and login of the migration job, or null for a service without a database."
  type = object({
    command         = list(string)
    env             = optional(map(string), {})
    secrets         = optional(map(object({ name = string, version = string })), {})
    timeout_seconds = optional(number, 1800)
  })
  default = null
}
