locals {
  api_effective_image = coalesce(var.api_image, var.placeholder_image)
  web_effective_image = coalesce(var.web_image, var.placeholder_image)

  api_using_placeholder = local.api_effective_image == var.placeholder_image
  web_using_placeholder = local.web_effective_image == var.placeholder_image

  # The quickstart bootstrap image serves HTTP on port 80; real non-root containers
  # use unprivileged ports (8000 for FastAPI, 8080 for nginx).
  api_target_port = local.api_using_placeholder ? 80 : var.api_target_port
  web_target_port = local.web_using_placeholder ? 80 : var.web_target_port

  # Microsoft Entra ID built-in authentication (Easy Auth) inputs and secret routing.
  entra_auth_tenant_id_clean = var.entra_auth_tenant_id != null ? trimspace(var.entra_auth_tenant_id) : ""
  entra_auth_client_id_clean = var.entra_auth_client_id != null ? trimspace(var.entra_auth_client_id) : ""
  entra_auth_kv_uri_clean    = var.entra_auth_client_secret_kv_uri != null ? trimspace(var.entra_auth_client_secret_kv_uri) : ""

  entra_auth_has_tenant_id     = local.entra_auth_tenant_id_clean != "" && !startswith(local.entra_auth_tenant_id_clean, "<")
  entra_auth_has_client_id     = local.entra_auth_client_id_clean != "" && !startswith(local.entra_auth_client_id_clean, "<")
  entra_auth_use_kv_secret     = local.entra_auth_kv_uri_clean != "" && !startswith(local.entra_auth_kv_uri_clean, "<")
  entra_auth_use_inline_secret = nonsensitive(var.entra_auth_client_secret != null && trimspace(var.entra_auth_client_secret) != "" && !startswith(trimspace(var.entra_auth_client_secret), "<"))
  entra_auth_has_secret        = local.entra_auth_use_kv_secret || local.entra_auth_use_inline_secret

  # Secret name from https://<vault>/secrets/<name>[/<version>], used to scope the web identity's role.
  entra_auth_kv_secret_name = local.entra_auth_use_kv_secret ? split("/", trimprefix(local.entra_auth_kv_uri_clean, "https://"))[2] : ""

  # Service-to-service authentication from outside-in-web to outside-in-api.
  entra_api_auth_client_id_clean = var.entra_api_auth_client_id != null ? trimspace(var.entra_api_auth_client_id) : ""
  entra_api_auth_has_client_id   = local.entra_api_auth_client_id_clean != "" && !startswith(local.entra_api_auth_client_id_clean, "<")
  entra_api_auth_audience        = "api://${local.entra_api_auth_client_id_clean}"

  entra_auth_effective_audiences = local.entra_auth_has_client_id ? distinct(compact(concat(
    [
      local.entra_auth_client_id_clean,
      "api://${local.entra_auth_client_id_clean}",
    ],
    var.entra_auth_allowed_audiences,
  ))) : var.entra_auth_allowed_audiences
}

resource "azurerm_container_app" "api" {
  name                         = "${var.name_prefix}-api"
  container_app_environment_id = data.azurerm_container_app_environment.shared.id
  resource_group_name          = azurerm_resource_group.this.name
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = var.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.workload.id]
  }

  registry {
    server   = data.azurerm_container_registry.shared.login_server
    identity = azurerm_user_assigned_identity.workload.id
  }

  dynamic "secret" {
    for_each = local.has_app_insights && var.enable_foundry_tracing ? [1] : []
    content {
      name  = "appinsights-connection-string"
      value = data.azurerm_application_insights.shared[0].connection_string
    }
  }

  ingress {
    external_enabled = false
    # Callers send bearer tokens, so plain HTTP is redirected to HTTPS even inside the environment.
    allow_insecure_connections = !var.api_auth_enforced
    target_port                = local.api_target_port
    transport                  = "http"

    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = 1
    max_replicas = 3

    container {
      name   = "api"
      image  = local.api_effective_image
      cpu    = var.app_cpu
      memory = var.app_memory

      env {
        name  = "OUTSIDE_IN_AGENT_MODE"
        value = var.agent_mode
      }
      env {
        name  = "OUTSIDE_IN_STORAGE_MODE"
        value = "azure_blob"
      }
      env {
        name  = "OUTSIDE_IN_WORKFLOW_BACKEND"
        value = var.workflow_backend
      }
      env {
        name  = "OUTSIDE_IN_AUTH_MODE"
        value = "managed-identity"
      }
      env {
        name  = "AZURE_CLIENT_ID"
        value = azurerm_user_assigned_identity.workload.client_id
      }
      env {
        name  = "OUTSIDE_IN_FOUNDRY_OPENAI_ENDPOINT"
        value = local.foundry_openai_endpoint
      }
      env {
        name  = "OUTSIDE_IN_FOUNDRY_SERVICES_ENDPOINT"
        value = local.foundry_services_endpoint
      }
      env {
        name  = "OUTSIDE_IN_FOUNDRY_PROJECT_ENDPOINT"
        value = local.foundry_project_endpoint
      }
      env {
        name  = "OUTSIDE_IN_FOUNDRY_SPEECH_ENDPOINT"
        value = local.foundry_speech_endpoint
      }
      env {
        name  = "OUTSIDE_IN_FOUNDRY_RESOURCE_ID"
        value = data.azapi_resource.foundry_account.id
      }
      env {
        name  = "OUTSIDE_IN_GPT_DEPLOYMENT"
        value = var.gpt_deployment_name
      }
      env {
        name  = "OUTSIDE_IN_DECISION_DEPLOYMENT"
        value = var.decision_deployment_name
      }
      env {
        name  = "OUTSIDE_IN_DECISION_MODEL_NAME"
        value = var.decision_model_name
      }
      env {
        name  = "OUTSIDE_IN_EMBEDDING_DEPLOYMENT"
        value = var.embedding_deployment_name
      }
      env {
        name  = "OUTSIDE_IN_STORAGE_ACCOUNT_URL"
        value = local.storage_blob_endpoint
      }
      env {
        name  = "OUTSIDE_IN_STORAGE_CONTAINER"
        value = var.storage_container_name
      }
      env {
        name  = "OUTSIDE_IN_STORAGE_RESOURCE_ID"
        value = data.azurerm_storage_account.shared.id
      }
      env {
        name  = "OUTSIDE_IN_SEARCH_ENDPOINT"
        value = local.search_endpoint
      }
      env {
        name  = "OUTSIDE_IN_FOUNDRY_IQ_API_VERSION"
        value = var.foundry_iq_api_version
      }
      env {
        name  = "OUTSIDE_IN_FOUNDRY_IQ_BLOB_KS"
        value = var.foundry_iq_blob_ks_name
      }
      env {
        name  = "OUTSIDE_IN_FOUNDRY_IQ_RESEARCH_KB"
        value = var.foundry_iq_research_kb_name
      }
      env {
        name  = "OUTSIDE_IN_WEB_SEARCH_REASONING_EFFORT"
        value = var.web_search_reasoning_effort
      }
      env {
        name  = "OUTSIDE_IN_FACET_SWEEP_COOLDOWN_HOURS"
        value = tostring(var.facet_sweep_cooldown_hours)
      }
      env {
        name  = "OUTSIDE_IN_WEB_SEARCH_MAX_ALLOWED_DOMAINS"
        value = tostring(var.web_search_max_allowed_domains)
      }
      env {
        name  = "OUTSIDE_IN_HOSTED_NEWS_SCOUT"
        value = var.hosted_news_scout_name
      }
      env {
        name  = "OUTSIDE_IN_HOSTED_TRUSTED_SITE_SCOUT"
        value = var.hosted_trusted_site_scout_name
      }
      env {
        name  = "OUTSIDE_IN_HOSTED_RESEARCH_AUTHOR"
        value = var.hosted_research_author_name
      }
      env {
        name  = "OUTSIDE_IN_HOSTED_FEEDBACK_PROVIDER"
        value = var.hosted_feedback_provider_name
      }
      env {
        name  = "OUTSIDE_IN_HOSTED_PODCAST_PRODUCER"
        value = var.hosted_podcast_producer_name
      }
      env {
        name  = "OUTSIDE_IN_HOSTED_ACTION_AGENT"
        value = var.hosted_action_agent_name
      }
      env {
        name  = "OUTSIDE_IN_ACTION_MIN_IMPORTANCE"
        value = tostring(var.action_min_importance_score)
      }
      env {
        name  = "OUTSIDE_IN_ACTION_MIN_NOVELTY"
        value = tostring(var.action_min_novelty_score)
      }
      env {
        name  = "OUTSIDE_IN_ACTION_MIN_BREADTH"
        value = tostring(var.action_min_breadth_score)
      }
      env {
        name  = "OUTSIDE_IN_PODCAST_TTS_FORMAT"
        value = var.podcast_tts_output_format
      }
      env {
        name  = "OUTSIDE_IN_ALLOW_DIRECT_INTERNET"
        value = tostring(var.allow_direct_internet)
      }
      env {
        name  = "OUTSIDE_IN_ENABLE_TRACING"
        value = tostring(var.enable_foundry_tracing)
      }
      env {
        name  = "OUTSIDE_IN_ENABLE_TRACING_CONTENT"
        value = tostring(var.enable_foundry_tracing && var.enable_foundry_tracing_content)
      }
      env {
        name  = "ENABLE_INSTRUMENTATION"
        value = tostring(var.enable_foundry_tracing)
      }
      env {
        name  = "ENABLE_SENSITIVE_DATA"
        value = tostring(var.enable_foundry_tracing && var.enable_foundry_tracing_content)
      }
      env {
        name  = "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT"
        value = tostring(var.enable_foundry_tracing && var.enable_foundry_tracing_content)
      }
      env {
        name  = "OTEL_SERVICE_NAME"
        value = "${var.name_prefix}-api"
      }
      env {
        name  = "APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL"
        value = tostring(!var.allow_direct_internet)
      }
      env {
        name  = "APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED"
        value = tostring(!var.allow_direct_internet)
      }
      dynamic "env" {
        for_each = local.has_app_insights && var.enable_foundry_tracing ? [1] : []
        content {
          name        = "APPLICATIONINSIGHTS_CONNECTION_STRING"
          secret_name = "appinsights-connection-string"
        }
      }

      dynamic "readiness_probe" {
        for_each = local.api_using_placeholder ? [] : [1]
        content {
          transport               = "HTTP"
          port                    = local.api_target_port
          path                    = "/health"
          initial_delay           = 5
          interval_seconds        = 15
          timeout                 = 5
          failure_count_threshold = 3
        }
      }
    }
  }

  depends_on = [
    azapi_resource.foundry_project,
    azapi_resource.storage_container,
    azurerm_role_assignment.acr_pull_workload,
    azurerm_role_assignment.storage_blob_workload,
    azurerm_role_assignment.foundry_openai_user_workload,
    azurerm_role_assignment.foundry_cognitive_user_workload,
    azurerm_role_assignment.foundry_speech_user_workload,
    azurerm_role_assignment.foundry_decision_invoke_workload,
    azurerm_role_assignment.foundry_user_workload,
    azurerm_role_assignment.foundry_agent_consumer_workload,
    azurerm_role_assignment.search_index_data_workload,
    azurerm_role_assignment.search_service_contributor_workload,
    azurerm_role_assignment.key_vault_secrets_user_workload,
    azurerm_role_assignment.app_insights_metrics_workload,
  ]
}

resource "azurerm_container_app" "web" {
  name                         = "${var.name_prefix}-web"
  container_app_environment_id = data.azurerm_container_app_environment.shared.id
  resource_group_name          = azurerm_resource_group.this.name
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = var.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.web.id]
  }

  registry {
    server   = data.azurerm_container_registry.shared.login_server
    identity = azurerm_user_assigned_identity.web.id
  }

  dynamic "secret" {
    for_each = local.entra_auth_use_kv_secret ? [1] : []
    content {
      name                = "entra-client-secret"
      key_vault_secret_id = local.entra_auth_kv_uri_clean
      identity            = azurerm_user_assigned_identity.web.id
    }
  }

  dynamic "secret" {
    for_each = !local.entra_auth_use_kv_secret && local.entra_auth_use_inline_secret ? [1] : []
    content {
      name  = "entra-client-secret"
      value = var.entra_auth_client_secret
    }
  }

  ingress {
    # Because the shared ACA Environment is internal-only, external_enabled = true
    # exposes HTTPS solely on the environment's private VNet static IP (zero Public IP).
    external_enabled           = true
    allow_insecure_connections = false
    target_port                = local.web_target_port
    transport                  = "http"

    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = 1
    max_replicas = 2

    container {
      name   = "web"
      image  = local.web_effective_image
      cpu    = var.app_cpu
      memory = var.app_memory

      env {
        name  = "API_UPSTREAM"
        value = "${azurerm_container_app.api.ingress[0].fqdn}:443"
      }
      env {
        name  = "API_UPSTREAM_SCHEME"
        value = "https"
      }
      env {
        name  = "API_AUTH_RESOURCE"
        value = local.entra_api_auth_audience
      }
      env {
        name  = "API_AUTH_CLIENT_ID"
        value = azurerm_user_assigned_identity.web.client_id
      }

      dynamic "readiness_probe" {
        for_each = local.web_using_placeholder ? [] : [1]
        content {
          transport               = "HTTP"
          port                    = local.web_target_port
          path                    = "/health"
          initial_delay           = 3
          interval_seconds        = 15
          timeout                 = 5
          failure_count_threshold = 3
        }
      }
    }
  }

  lifecycle {
    precondition {
      condition     = local.entra_api_auth_has_client_id
      error_message = "Microsoft Entra ID authentication is mandatory for outside-in-api. Run scripts/New-OutsideInEntraApp.ps1 -ApiOnly before terraform plan/apply to populate entra_api_auth_client_id."
    }
    precondition {
      condition     = !var.require_entra_auth || (local.entra_auth_has_tenant_id && local.entra_auth_has_client_id && local.entra_auth_has_secret)
      error_message = "Microsoft Entra ID authentication is mandatory for outside-in-web (no unauthenticated apps allowed). Run scripts/New-OutsideInEntraApp.ps1 before terraform plan/apply to populate entra_auth_tenant_id, entra_auth_client_id, and either entra_auth_client_secret_kv_uri or entra_auth_client_secret."
    }
  }

  depends_on = [
    azurerm_role_assignment.acr_pull_web,
    azurerm_role_assignment.key_vault_secret_user_web,
    azurerm_container_app.api,
  ]
}

# outside-in-api accepts only tokens issued to the web managed identity. Other apps share the Container
# Apps environment and can reach the internal ingress, so network placement alone is not access control.
resource "azapi_resource" "api_auth_config" {
  count = var.api_auth_enforced ? 1 : 0

  type      = "Microsoft.App/containerApps/authConfigs@2024-03-01"
  name      = "current"
  parent_id = azurerm_container_app.api.id

  body = {
    properties = {
      platform = {
        enabled = true
      }
      globalValidation = {
        unauthenticatedClientAction = "Return401"
      }
      httpSettings = {
        requireHttps = true
      }
      login = {
        tokenStore = {
          enabled = false
        }
      }
      identityProviders = {
        azureActiveDirectory = {
          enabled = true
          registration = {
            clientId     = local.entra_api_auth_client_id_clean
            openIdIssuer = "https://login.microsoftonline.com/${local.entra_auth_tenant_id_clean}/v2.0"
          }
          validation = {
            allowedAudiences = [
              local.entra_api_auth_client_id_clean,
              local.entra_api_auth_audience,
            ]
            defaultAuthorizationPolicy = {
              allowedApplications = [azurerm_user_assigned_identity.web.client_id]
              allowedPrincipals = {
                identities = [azurerm_user_assigned_identity.web.principal_id]
              }
            }
          }
        }
      }
    }
  }

  # The web app must already be sending tokens before the API starts requiring them.
  depends_on = [azurerm_container_app.web]
}

resource "azapi_resource" "web_auth_config" {
  type      = "Microsoft.App/containerApps/authConfigs@2024-03-01"
  name      = "current"
  parent_id = azurerm_container_app.web.id

  body = {
    properties = {
      platform = {
        enabled = true
      }
      globalValidation = {
        unauthenticatedClientAction = "RedirectToLoginPage"
        redirectToProvider          = "azureactivedirectory"
      }
      httpSettings = {
        requireHttps = true
        forwardProxy = {
          convention = "Standard"
        }
      }
      login = {
        preserveUrlFragmentsForLogins = true
        # Container Apps are stateless and require a Blob Storage SAS container to enable
        # tokenStore; Outside-in Insights authenticates users via encrypted Easy Auth session
        # cookies and accesses Azure services via the workload UAMI (zero SAS keys).
        tokenStore = {
          enabled = false
        }
      }
      identityProviders = {
        azureActiveDirectory = {
          enabled = true
          registration = {
            clientId                = local.entra_auth_client_id_clean
            clientSecretSettingName = "entra-client-secret"
            openIdIssuer            = "https://login.microsoftonline.com/${local.entra_auth_tenant_id_clean}/v2.0"
          }
          validation = {
            allowedAudiences = local.entra_auth_effective_audiences
          }
        }
      }
    }
  }

  lifecycle {
    precondition {
      condition     = !var.require_entra_auth || (local.entra_auth_has_tenant_id && local.entra_auth_has_client_id && local.entra_auth_has_secret)
      error_message = "Microsoft Entra ID authentication is mandatory for outside-in-web (no unauthenticated apps allowed). Run scripts/New-OutsideInEntraApp.ps1 before terraform plan/apply to populate entra_auth_tenant_id, entra_auth_client_id, and either entra_auth_client_secret_kv_uri or entra_auth_client_secret."
    }
  }

  depends_on = [azurerm_container_app.web]
}
