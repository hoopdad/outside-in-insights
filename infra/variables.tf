variable "subscription_id" {
  description = "Target Azure subscription ID for Outside-in Insights resources and shared lab data lookups."
  type        = string

  validation {
    condition     = length(trimspace(var.subscription_id)) > 0
    error_message = "subscription_id must be a non-empty Azure subscription ID."
  }
}

variable "location" {
  description = "Azure region for workload resources."
  type        = string
  default     = "eastus2"
}

variable "name_prefix" {
  description = "Naming prefix applied to workload-owned resources."
  type        = string
  default     = "outside-in"
}

variable "resource_group_name" {
  description = "Resource group created to own Outside-in Insights workload resources (UAMI, Container Apps, optional references)."
  type        = string
  default     = "outside-in-insights-rg"
}

# ---------------------------------------------------------------------------
# Shared Lab Resources (Reused by Reference)
# ---------------------------------------------------------------------------

variable "foundry_resource_group_name" {
  description = "Resource group containing the existing shared Microsoft Foundry (Cognitive Services) account."
  type        = string
}

variable "foundry_account_name" {
  description = "Name of the existing shared Microsoft Foundry account."
  type        = string
}

variable "foundry_project_name" {
  description = "Name of the new Microsoft Foundry project created under the shared Foundry account."
  type        = string
  default     = "outside-in-insights"
}

variable "storage_resource_group_name" {
  description = "Resource group containing the existing shared Azure Storage account."
  type        = string
}

variable "storage_account_name" {
  description = "Name of the existing shared Azure Storage account."
  type        = string
}

variable "storage_container_name" {
  description = "Blob container name created via ARM control-plane on the shared Storage account."
  type        = string
  default     = "outside-in-insights"
}

variable "search_resource_group_name" {
  description = "Resource group containing the existing shared Foundry IQ (Azure AI Search) service."
  type        = string
}

variable "search_service_name" {
  description = "Name of the existing shared Foundry IQ (Azure AI Search) service."
  type        = string
}

variable "search_managed_identity_principal_id" {
  description = "Optional principal ID of the shared AI Search service managed identity so it receives Storage Blob Data Contributor on the workload container."
  type        = string
  default     = null
  nullable    = true
}

variable "key_vault_resource_group_name" {
  description = "Resource group containing the existing shared Azure Key Vault."
  type        = string
}

variable "key_vault_name" {
  description = "Name of the existing shared Azure Key Vault."
  type        = string
}

variable "acr_resource_group_name" {
  description = "Resource group containing the existing shared Azure Container Registry."
  type        = string
}

variable "acr_name" {
  description = "Name of the existing shared Azure Container Registry."
  type        = string
}

variable "aca_environment_resource_group_name" {
  description = "Resource group containing the existing internal Azure Container Apps Environment."
  type        = string
}

variable "aca_environment_name" {
  description = "Name of the existing internal Azure Container Apps Environment."
  type        = string
}

# ---------------------------------------------------------------------------
# Model Deployments, Foundry IQ, and Hosted Agents
# ---------------------------------------------------------------------------

variable "gpt_deployment_name" {
  description = "Foundry deployment name for the primary reasoning model."
  type        = string
  default     = "gpt-6.2-sol"
}

variable "decision_deployment_name" {
  description = "Foundry deployment name for the Microsoft Decision evaluator model."
  type        = string
  default     = "Decision-1.1"
}

variable "decision_model_name" {
  description = "Logical Microsoft Decision model identifier sent to the Foundry model router/inference API."
  type        = string
  default     = "Microsoft-Decision-1.1"
}

variable "embedding_deployment_name" {
  description = "Foundry deployment name for text embeddings used by Foundry IQ."
  type        = string
  default     = "text-embedding-3-large"
}

variable "foundry_iq_api_version" {
  description = "Azure AI Search / Foundry IQ REST API version."
  type        = string
  default     = "2025-11-01-preview"
}

variable "foundry_iq_blob_ks_name" {
  description = "Foundry IQ Azure Blob Knowledge Source name for the strictly offline Research Author corpus."
  type        = string
  default     = "outside-in-blob-ks"
}

variable "foundry_iq_web_ks_name" {
  description = "[DEPRECATED - unused; scouts now use Foundry Responses API web_search directly over the Foundry private endpoint] Legacy Foundry IQ Web IQ Knowledge Source name kept only for external tfvars backwards compatibility."
  type        = string
  default     = ""
}

variable "foundry_iq_research_kb_name" {
  description = "Foundry IQ Knowledge Base name for the Research Author agent (blob-only, zero Internet)."
  type        = string
  default     = "outside-in-research-kb"
}

variable "foundry_iq_web_kb_name" {
  description = "[DEPRECATED - unused; scouts now use Foundry Responses API web_search directly over the Foundry private endpoint] Legacy Foundry IQ Web IQ Knowledge Base name kept only for external tfvars backwards compatibility."
  type        = string
  default     = ""
}

variable "web_search_reasoning_effort" {
  description = "Reasoning effort passed to Microsoft Foundry Responses API web_search (gpt-6.2-sol) during News Scout facet sweeps ('low', 'medium', or 'high')."
  type        = string
  default     = "medium"

  validation {
    condition     = contains(["low", "medium", "high"], var.web_search_reasoning_effort)
    error_message = "web_search_reasoning_effort must be one of 'low', 'medium', or 'high'."
  }
}

variable "facet_sweep_cooldown_hours" {
  description = "Per-goal-facet cooldown window in hours between News Scout Web IQ sweeps (default: 24 hours)."
  type        = number
  default     = 24

  validation {
    condition     = var.facet_sweep_cooldown_hours >= 0 && floor(var.facet_sweep_cooldown_hours) == var.facet_sweep_cooldown_hours
    error_message = "facet_sweep_cooldown_hours must be a non-negative integer."
  }
}

variable "web_search_max_allowed_domains" {
  description = "Maximum trusted domains per Foundry Responses API web_search filters.allowed_domains chunk (verified API hard limit is 100; larger trusted lists are chunked across requests)."
  type        = number
  default     = 100

  validation {
    condition     = var.web_search_max_allowed_domains >= 1 && var.web_search_max_allowed_domains <= 100 && floor(var.web_search_max_allowed_domains) == var.web_search_max_allowed_domains
    error_message = "web_search_max_allowed_domains must be an integer between 1 and 100."
  }
}

variable "hosted_news_scout_name" {
  description = "Foundry Hosted Agent name for the News Scout workflow."
  type        = string
  default     = "outside-in-news-scout"
}

variable "hosted_trusted_site_scout_name" {
  description = "Foundry Hosted Agent name for the Trusted Source Scout workflow."
  type        = string
  default     = "outside-in-trusted-site-scout"
}

variable "hosted_research_author_name" {
  description = "Foundry Hosted Agent name for the Research Author workflow."
  type        = string
  default     = "outside-in-research-author"
}

variable "hosted_feedback_provider_name" {
  description = "Foundry Hosted Agent name for the Feedback Provider workflow."
  type        = string
  default     = "outside-in-feedback-provider"
}

variable "hosted_podcast_producer_name" {
  description = "Foundry Hosted Agent name for the Weekly Podcast Producer workflow."
  type        = string
  default     = "outside-in-podcast-producer"
}

variable "podcast_tts_output_format" {
  description = "Azure AI / Foundry Speech TTS audio output format for weekly podcast synthesis."
  type        = string
  default     = "audio-24khz-160kbitrate-mono-mp3"
}

# ---------------------------------------------------------------------------
# Container Apps Runtime & Images
# ---------------------------------------------------------------------------

variable "api_image" {
  description = "Container image (recommended immutable digest) for the FastAPI/MAF backend. Defaults to placeholder_image during bootstrap."
  type        = string
  default     = null
  nullable    = true
}

variable "web_image" {
  description = "Container image (recommended immutable digest) for the SPA + reverse-proxy web tier. Defaults to placeholder_image during bootstrap."
  type        = string
  default     = null
  nullable    = true
}

variable "placeholder_image" {
  description = "Initial public quickstart image used before real application images are pushed to the private ACR."
  type        = string
  default     = "mcr.microsoft.com/k8se/quickstart:latest"
}

variable "api_target_port" {
  description = "Container listening port for the real API container image (ignored while using placeholder_image)."
  type        = number
  default     = 8000
}

variable "web_target_port" {
  description = "Container listening port for the real non-root web container image (ignored while using placeholder_image)."
  type        = number
  default     = 8080
}

variable "app_cpu" {
  description = "vCPU allocation for each Container App."
  type        = number
  default     = 0.5
}

variable "app_memory" {
  description = "Memory allocation for each Container App."
  type        = string
  default     = "1Gi"
}

variable "agent_mode" {
  description = "Agent execution mode (Azure deployments require live Microsoft Foundry models: 'real')."
  type        = string
  default     = "real"

  validation {
    condition     = var.agent_mode == "real"
    error_message = "agent_mode must be 'real' for Azure deployments."
  }
}

variable "workflow_backend" {
  description = "Workflow execution backend: 'local' (in-process MAF) or 'hosted' (Foundry Hosted Agents over Private Link)."
  type        = string
  default     = "local"

  validation {
    condition     = contains(["local", "hosted"], var.workflow_backend)
    error_message = "workflow_backend must be either 'local' or 'hosted'."
  }
}

variable "allow_direct_internet" {
  description = "Whether agents may attempt direct outbound HTTP fetches. Keep false in deny-internet-outbound private subnets so web discovery flows exclusively through Foundry Responses API web_search (Web IQ) over the Foundry Private Endpoint."
  type        = bool
  default     = false
}

# ---------------------------------------------------------------------------
# Microsoft Foundry Tracing & Observability
# ---------------------------------------------------------------------------

variable "enable_foundry_tracing" {
  description = "Enable OpenTelemetry GenAI tracing from Outside-in Insights to the Microsoft Foundry project's connected Application Insights resource (enabled by default when deploying to Foundry)."
  type        = bool
  default     = true
}

variable "enable_foundry_tracing_content" {
  description = "Capture GenAI prompt, completion, and tool call content in Foundry Traces (`ENABLE_SENSITIVE_DATA` / `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT`). Set false to export span metadata and token counts only."
  type        = bool
  default     = true
}

variable "app_insights_resource_group_name" {
  description = "Optional resource group of the existing shared Application Insights component connected to the Foundry project (defaults to `foundry_resource_group_name` when `app_insights_name` is set)."
  type        = string
  default     = null
  nullable    = true
}

variable "app_insights_name" {
  description = "Optional name of the existing shared Application Insights resource connected to the Foundry project. When set, Terraform grants `Monitoring Metrics Publisher` RBAC and injects `APPLICATIONINSIGHTS_CONNECTION_STRING` as a Container App secret; when null, `outside-in-api` auto-discovers the connected App Insights resource from the Foundry project endpoint via Entra Managed Identity."
  type        = string
  default     = null
  nullable    = true
}

# ---------------------------------------------------------------------------
# Scheduled Container Apps Jobs (UTC Cron)
# ---------------------------------------------------------------------------

variable "enable_scheduled_jobs" {
  description = "Provision scheduled Azure Container Apps Jobs for News Scout (1-minute tick, max 1 due goal facet/run), Research Author (1-minute tick, offline clustering or drafting max 1 development/run), Trusted Source Scout (1-minute tick, max 1 candidate domain/run), and Weekly Podcast Producer (weekly Sundays top-7 re-rank + Trends to Watch) once api_image is set to a real application image."
  type        = bool
  default     = true
}

variable "news_scout_cron" {
  description = "UTC 5-field cron expression for the scheduled News Scout Container Apps Job (default: every minute '* * * * *', executing at most 1 due owner goal facet per run with a 24h per-facet cooldown via Foundry Responses API web_search + open companion search, exiting cleanly when idle and guarded by a storage single-flight lease)."
  type        = string
  default     = "* * * * *"

  validation {
    condition     = length(regexall("\\S+", var.news_scout_cron)) == 5
    error_message = "news_scout_cron must be a standard 5-field UTC cron expression (for example, \"* * * * *\")."
  }
}

variable "research_author_cron" {
  description = "UTC 5-field cron expression for the scheduled Research Author Container Apps Job (default: every minute '* * * * *', executing strictly offline clustering of a completed sweep or drafting at most 1 development per run from the Evidence Ledger + Foundry IQ Research KB, exiting cleanly when idle and guarded by a storage single-flight lease)."
  type        = string
  default     = "* * * * *"

  validation {
    condition     = length(regexall("\\S+", var.research_author_cron)) == 5
    error_message = "research_author_cron must be a standard 5-field UTC cron expression (for example, \"* * * * *\")."
  }
}

variable "trusted_site_scout_cron" {
  description = "UTC 5-field cron expression for the scheduled Trusted Source Scout Container Apps Job (default: every minute '* * * * *', vetting at most 1 candidate domain per run from open companion search results and trusted outbound links with a 24h candidate cooldown, exiting cleanly when idle and guarded by a storage single-flight lease)."
  type        = string
  default     = "* * * * *"

  validation {
    condition     = length(regexall("\\S+", var.trusted_site_scout_cron)) == 5
    error_message = "trusted_site_scout_cron must be a standard 5-field UTC cron expression (for example, \"* * * * *\")."
  }
}

variable "podcast_producer_cron" {
  description = "UTC 5-field cron expression for the scheduled Weekly Podcast Producer Container Apps Job (default: weekly Sundays at 08:00 UTC '0 8 * * 0', re-ranking the week's developments to the top 7 by novelty x breadth plus a citation-validated Trends to Watch closing segment)."
  type        = string
  default     = "0 8 * * 0"

  validation {
    condition     = length(regexall("\\S+", var.podcast_producer_cron)) == 5
    error_message = "podcast_producer_cron must be a standard 5-field UTC cron expression (for example, \"0 8 * * 0\")."
  }
}

# ---------------------------------------------------------------------------
# Microsoft Entra ID Authentication (Web Container App — Enforced)
# ---------------------------------------------------------------------------

variable "require_entra_auth" {
  description = "Enforces Microsoft Entra ID built-in authentication on the web Container App. Unauthenticated web apps are prohibited in this environment."
  type        = bool
  default     = true

  validation {
    condition     = var.require_entra_auth == true
    error_message = "require_entra_auth must remain true: unauthenticated web apps are not allowed in this environment."
  }
}

variable "entra_auth_tenant_id" {
  description = "Microsoft Entra ID directory (tenant) ID used for single-tenant OpenID Connect issuer validation on outside-in-web."
  type        = string
  default     = null
  nullable    = true
}

variable "entra_auth_client_id" {
  description = "Microsoft Entra ID Application (client) ID registered for outside-in-web built-in authentication."
  type        = string
  default     = null
  nullable    = true
}

variable "entra_auth_client_secret_kv_uri" {
  description = "Versionless Azure Key Vault secret URI holding the Entra App Registration client secret (read via the workload UAMI's Key Vault Secrets User role)."
  type        = string
  default     = null
  nullable    = true
}

variable "entra_auth_client_secret" {
  description = "Fallback Entra App Registration client secret stored only in gitignored infra/terraform.tfvars when the private Key Vault data plane is unreachable from the operator workstation."
  type        = string
  default     = null
  nullable    = true
  sensitive   = true
}

variable "entra_auth_allowed_audiences" {
  description = "Additional JWT audience values accepted by outside-in-web Easy Auth. Both entra_auth_client_id and api://<entra_auth_client_id> are always included automatically."
  type        = list(string)
  default     = []
}

# ---------------------------------------------------------------------------
# Identity & RBAC Grants
# ---------------------------------------------------------------------------

variable "hosted_agent_identities" {
  description = "Optional map of logical hosted agent name => Entra ID principal ID to receive least-privilege Storage, Foundry, Speech, Decision-1.1, and AI Search RBAC grants."
  type        = map(string)
  default     = {}
}

variable "operator_principal_object_id" {
  description = "Optional Entra ID object ID of an operator to grant Foundry Project Manager / User and Storage Blob Data Contributor on the workload container."
  type        = string
  default     = null
  nullable    = true
}

# ---------------------------------------------------------------------------
# Optional Reference-Only Static Web App & Policy Exception Controls
# ---------------------------------------------------------------------------

variable "enable_public_swa_reference" {
  description = "Reference-only toggle (NOT recommended for private VNet deployments). When true, provisions an Azure Static Web App reference resource."
  type        = bool
  default     = false
}

variable "swa_location" {
  description = "Supported Azure Static Web Apps region used only when enable_public_swa_reference = true."
  type        = string
  default     = "westeurope"
}

variable "apply_security_control_ignore_tag" {
  description = "Optional tag toggle for organizations that use a temporary SecurityControl = 'Ignore' tag on reference public SWA deployments."
  type        = bool
  default     = false
}

variable "public_ip_first_party_tag" {
  description = "Optional IP tag value if a Public IP is ever provisioned under policies requiring ipTags."
  type        = string
  default     = "/Unprivileged"
}

variable "tags" {
  description = "Common tags applied to all workload-owned resources."
  type        = map(string)
  default = {
    workload   = "outside-in-insights"
    managed_by = "terraform"
  }
}
