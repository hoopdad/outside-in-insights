# ---------------------------------------------------------------------------
# Scheduled Azure Container Apps Jobs (Zero Public IPs, Zero Extra Images)
# ---------------------------------------------------------------------------
# Runs the four recurring Outside-in Insights agent workflows on UTC cron
# schedules inside the shared internal ACA Environment:
#   - news_scout         (default: daily at 06:00 UTC)
#   - research_author    (default: daily at 06:30 UTC — runs after News Scout)
#   - trusted_site_scout (default: weekly Mondays at 07:00 UTC)
#   - podcast_producer   (default: weekly Sundays at 08:00 UTC — extended timeout
#                         for script evaluation + Foundry Speech TTS synthesis)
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
      replica_timeout_in_seconds = 600
      job_timeout_s              = "540"
    }
    research_author = {
      name_suffix                = "research-author-job"
      workflow                   = "research_author"
      cron                       = var.research_author_cron
      replica_timeout_in_seconds = 600
      job_timeout_s              = "540"
    }
    trusted_site_scout = {
      name_suffix                = "site-scout-job"
      workflow                   = "trusted_site_scout"
      cron                       = var.trusted_site_scout_cron
      replica_timeout_in_seconds = 600
      job_timeout_s              = "540"
    }
    podcast_producer = {
      name_suffix                = "podcast-producer-job"
      workflow                   = "podcast_producer"
      cron                       = var.podcast_producer_cron
      replica_timeout_in_seconds = 900
      job_timeout_s              = "840"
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
  replica_timeout_in_seconds   = each.value.replica_timeout_in_seconds
  replica_retry_limit          = 1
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
    }
  }

  depends_on = [
    azurerm_role_assignment.acr_pull_workload,
    azurerm_container_app.api,
  ]
}
