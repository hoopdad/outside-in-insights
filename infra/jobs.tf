# ---------------------------------------------------------------------------
# Scheduled Azure Container Apps Jobs (Zero Public IPs, Zero Extra Images)
# ---------------------------------------------------------------------------
# Systems Thinking continuous single-item flow architecture inside the shared
# internal ACA Environment:
#   - news_scout         (default: '* * * * *' — every minute, max 1 item/run)
#   - trusted_site_scout (default: '* * * * *' — every minute, max 1 item/run)
#   - research_author    (default: '* * * * *' — every minute, max 1 item/run)
#   - podcast_producer   (default: '0 8 * * 0' — weekly Sundays at 08:00 UTC,
#                         extended timeout for 7-story Stock drain + Foundry
#                         Speech TTS synthesis)
#
# Continuous single-item flow guardrails for the three 1-minute jobs:
#   - Each tick processes at most 1 item (`OUTSIDE_IN_JOB_MAX_ITEMS = "1"`) so
#     work flows smoothly through storage stocks without large batch spikes.
#   - A storage single-flight lease prevents overlapping executions when a
#     single item's 4-cycle LLM+Eval loop spans >60s; lease-skipped and idle /
#     nothing-to-work-on runs exit cleanly with status 0 (never an error).
#   - `parallelism = 1`, `replica_completion_count = 1`, and
#     `replica_retry_limit = 0` prevent a failed minute tick from stacking
#     retries on top of the next minute's trigger (`podcast_producer` keeps
#     `replica_retry_limit = 1` for its weekly schedule).
#   - `replica_timeout_in_seconds = 300` with runner timeout `240s` bounds
#     each single-item run while still allowing a full 4-cycle LLM+Eval loop.
#
# Feedback Provider remains event-driven via owner submissions in the web UI.
# Each job reuses `local.api_effective_image` and calls `outside-in-api` over
# the internal ACA HTTP mesh. Jobs are omitted during initial quickstart
# placeholder bootstrap so the placeholder container is never invoked as a
# Python job runner.
# ---------------------------------------------------------------------------

locals {
  scheduled_jobs = {
    news_scout = {
      name_suffix                = "news-scout-job"
      workflow                   = "news_scout"
      cron                       = var.news_scout_cron
      replica_timeout_in_seconds = 300
      replica_retry_limit        = 0
      job_timeout_s              = "240"
      max_items                  = "1"
    }
    research_author = {
      name_suffix                = "research-author-job"
      workflow                   = "research_author"
      cron                       = var.research_author_cron
      replica_timeout_in_seconds = 300
      replica_retry_limit        = 0
      job_timeout_s              = "240"
      max_items                  = "1"
    }
    trusted_site_scout = {
      name_suffix                = "site-scout-job"
      workflow                   = "trusted_site_scout"
      cron                       = var.trusted_site_scout_cron
      replica_timeout_in_seconds = 300
      replica_retry_limit        = 0
      job_timeout_s              = "240"
      max_items                  = "1"
    }
    podcast_producer = {
      name_suffix                = "podcast-producer-job"
      workflow                   = "podcast_producer"
      cron                       = var.podcast_producer_cron
      replica_timeout_in_seconds = 900
      replica_retry_limit        = 1
      job_timeout_s              = "840"
      max_items                  = null
    }
  }

  active_scheduled_jobs = var.enable_scheduled_jobs && !local.api_using_placeholder ? local.scheduled_jobs : {}
}

resource "azurerm_container_app_job" "scheduled" {
  for_each = local.active_scheduled_jobs

  name                         = "${var.name_prefix}-${each.value.name_suffix}"
  location                     = data.azurerm_container_app_environment.shared.location
  resource_group_name          = azurerm_resource_group.this.name
  container_app_environment_id = data.azurerm_container_app_environment.shared.id
  workload_profile_name        = "Consumption"
  replica_timeout_in_seconds   = each.value.replica_timeout_in_seconds
  replica_retry_limit          = each.value.replica_retry_limit
  tags                         = var.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.workload.id]
  }

  registry {
    server   = data.azurerm_container_registry.shared.login_server
    identity = azurerm_user_assigned_identity.workload.id
  }

  schedule_trigger_config {
    cron_expression          = each.value.cron
    parallelism              = 1
    replica_completion_count = 1
  }

  template {
    container {
      name    = replace(each.key, "_", "-")
      image   = local.api_effective_image
      cpu     = var.app_cpu
      memory  = var.app_memory
      command = ["python", "-m", "outside_in_agents.helpers.job_runner", "--workflow", each.value.workflow]

      env {
        name  = "OUTSIDE_IN_API_BASE_URL"
        value = "http://${azurerm_container_app.api.name}"
      }
      env {
        name  = "OUTSIDE_IN_JOB_TIMEOUT_S"
        value = each.value.job_timeout_s
      }
      dynamic "env" {
        for_each = each.value.max_items != null ? [each.value.max_items] : []
        content {
          name  = "OUTSIDE_IN_JOB_MAX_ITEMS"
          value = env.value
        }
      }
    }
  }

  depends_on = [
    azurerm_role_assignment.acr_pull_workload,
    azurerm_container_app.api,
  ]
}
