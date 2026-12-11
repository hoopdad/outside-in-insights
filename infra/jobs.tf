# ---------------------------------------------------------------------------
# Scheduled Azure Container Apps Jobs (Zero Public IPs, Zero Extra Images)
# ---------------------------------------------------------------------------
# Systems Thinking continuous single-unit flow architecture inside the shared
# internal ACA Environment (all 4 map keys are state-pinned — never rename):
#   - news_scout         (default: '* * * * *' — every minute, executes at most
#                         1 due owner goal facet sweep per run with a 24h
#                         per-facet cooldown via Foundry Responses API
#                         web_search across trusted allowed_domains + 1 open
#                         companion search for candidate domain discovery)
#   - trusted_site_scout (default: '* * * * *' — every minute, vets at most 1
#                         candidate domain per run from open companion search
#                         and trusted outbound links with a 24h cooldown)
#   - research_author    (default: '* * * * *' — every minute, strictly offline:
#                         clusters 1 completed sweep into Developments or drafts
#                         at most 1 pending Development per run from the
#                         Evidence Ledger + Foundry IQ Research KB)
#   - podcast_producer   (default: '0 8 * * 0' — weekly Sundays at 08:00 UTC,
#                         re-ranks the week's developments to top 7 by
#                         novelty x breadth + offline citation-validated
#                         Trends to Watch closing segment + Foundry Speech TTS)
#
# Continuous single-unit flow guardrails for the three 1-minute jobs:
#   - Each tick processes at most 1 work unit (`OUTSIDE_IN_JOB_MAX_ITEMS = "1"`)
#     so work flows smoothly across storage stocks (Evidence Ledger, Companion
#     Candidate Queue, Development Stock) without large batch spikes.
#   - A storage single-flight lease prevents overlapping executions when a
#     facet sweep or 4-cycle LLM+Citation-Validator+Eval loop spans >60s;
#     lease-skipped and idle / nothing-to-work-on runs exit cleanly with
#     status 0 (never an error).
#   - `parallelism = 1`, `replica_completion_count = 1`, and
#     `replica_retry_limit = 0` prevent a failed minute tick from stacking
#     retries on top of the next minute's trigger (`podcast_producer` keeps
#     `replica_retry_limit = 1` for its weekly schedule).
#   - `replica_timeout_in_seconds = 300` with runner timeout `240s` bounds
#     each single-unit run while allowing agentic web_search sweeps or a full
#     4-cycle offline authoring + eval loop.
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
