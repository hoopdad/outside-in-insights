locals {
  foundry_openai_endpoint   = "https://${var.foundry_account_name}.openai.azure.com"
  foundry_services_endpoint = "https://${var.foundry_account_name}.services.ai.azure.com"
  foundry_project_endpoint  = "${local.foundry_services_endpoint}/api/projects/${var.foundry_project_name}"
  foundry_speech_endpoint   = "https://${var.foundry_account_name}.cognitiveservices.azure.com"
  search_endpoint           = "https://${var.search_service_name}.search.windows.net"
  storage_blob_endpoint     = trimsuffix(data.azurerm_storage_account.shared.primary_blob_endpoint, "/")

  # Well-known Microsoft Entra built-in RBAC role definition IDs for Microsoft Foundry.
  foundry_user_role_id            = "/subscriptions/${var.subscription_id}/providers/Microsoft.Authorization/roleDefinitions/53ca6127-db72-4b80-b1b0-d745d6d5456d"
  foundry_project_manager_role_id = "/subscriptions/${var.subscription_id}/providers/Microsoft.Authorization/roleDefinitions/eadc314b-1a2d-4efa-be10-5d325db5065e"
  foundry_agent_consumer_role_id  = "/subscriptions/${var.subscription_id}/providers/Microsoft.Authorization/roleDefinitions/eed3b665-ab3a-47b6-8f48-c9382fb1dad6"

  has_operator_principal  = var.operator_principal_object_id != null && trimspace(var.operator_principal_object_id) != ""
  has_search_mi_principal = var.search_managed_identity_principal_id != null && trimspace(var.search_managed_identity_principal_id) != ""
  has_app_insights        = var.app_insights_name != null && trimspace(var.app_insights_name) != ""
  app_insights_rg_name    = (var.app_insights_resource_group_name != null && trimspace(var.app_insights_resource_group_name) != "") ? var.app_insights_resource_group_name : var.foundry_resource_group_name
}

resource "azurerm_resource_group" "this" {
  name     = var.resource_group_name
  location = var.location
  tags     = var.tags
}

resource "azurerm_user_assigned_identity" "workload" {
  name                = "${var.name_prefix}-id"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  tags                = var.tags
}

# outside-in-web runs as its own identity so outside-in-api can authorize that caller alone, and so the
# internet-facing tier holds none of the workload identity's Foundry, Storage or Search roles.
resource "azurerm_user_assigned_identity" "web" {
  name                = "${var.name_prefix}-web-id"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  tags                = var.tags
}

resource "azapi_resource" "foundry_project" {
  type      = "Microsoft.CognitiveServices/accounts/projects@2025-06-01"
  name      = var.foundry_project_name
  parent_id = data.azapi_resource.foundry_account.id
  location  = var.location
  tags      = var.tags

  identity {
    type = "SystemAssigned"
  }

  body = {
    properties = {
      displayName = "Outside-in Insights"
      description = "Outside-in Insights multi-agent research and feedback workflow project."
    }
  }

  response_export_values = ["identity.principalId", "properties.endpoints"]
}

# Created via ARM control-plane so provisioning succeeds even when the shared
# Storage Account has publicNetworkAccess = Disabled.
resource "azapi_resource" "storage_container" {
  type      = "Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01"
  name      = var.storage_container_name
  parent_id = "${data.azurerm_storage_account.shared.id}/blobServices/default"

  body = {
    properties = {
      publicAccess = "None"
    }
  }
}

# Least-privilege custom role scoped to the shared Foundry resource group for invoking
# Microsoft Decision models (Decision-1.1) via the AIServices providers data-plane.
resource "azurerm_role_definition" "decision_model_invoke" {
  name        = "${var.name_prefix}-decision-model-invoke"
  scope       = "/subscriptions/${var.subscription_id}/resourceGroups/${var.foundry_resource_group_name}"
  description = "Least-privilege data-plane action to invoke Microsoft Decision models (Decision-1.1) on the shared Foundry account."

  permissions {
    actions          = []
    not_actions      = []
    data_actions     = ["Microsoft.CognitiveServices/accounts/AIServices/providers/action"]
    not_data_actions = []
  }

  assignable_scopes = [
    "/subscriptions/${var.subscription_id}/resourceGroups/${var.foundry_resource_group_name}",
  ]
}

# ---------------------------------------------------------------------------
# ACR RBAC (Workload & Web UAMIs)
# ---------------------------------------------------------------------------

resource "azurerm_role_assignment" "acr_pull_web" {
  scope                            = data.azurerm_container_registry.shared.id
  role_definition_name             = "AcrPull"
  principal_id                     = azurerm_user_assigned_identity.web.principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "acr_pull_workload" {
  scope                            = data.azurerm_container_registry.shared.id
  role_definition_name             = "AcrPull"
  principal_id                     = azurerm_user_assigned_identity.workload.principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

# ---------------------------------------------------------------------------
# Storage Container RBAC (Scoped to outside-in-insights container for isolation)
# ---------------------------------------------------------------------------

resource "azurerm_role_assignment" "storage_blob_workload" {
  scope                            = azapi_resource.storage_container.id
  role_definition_name             = "Storage Blob Data Contributor"
  principal_id                     = azurerm_user_assigned_identity.workload.principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "storage_blob_foundry_project" {
  scope                            = azapi_resource.storage_container.id
  role_definition_name             = "Storage Blob Data Contributor"
  principal_id                     = azapi_resource.foundry_project.identity[0].principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "storage_blob_hosted_agents" {
  for_each = var.hosted_agent_identities

  scope                            = azapi_resource.storage_container.id
  role_definition_name             = "Storage Blob Data Contributor"
  principal_id                     = each.value
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "storage_blob_search_mi" {
  count = local.has_search_mi_principal ? 1 : 0

  scope                            = azapi_resource.storage_container.id
  role_definition_name             = "Storage Blob Data Contributor"
  principal_id                     = var.search_managed_identity_principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "storage_blob_operator" {
  count = local.has_operator_principal ? 1 : 0

  scope                = azapi_resource.storage_container.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = var.operator_principal_object_id
}

# ---------------------------------------------------------------------------
# Foundry Account RBAC (OpenAI User, Cognitive Services User, Speech User, Decision-1.1)
# ---------------------------------------------------------------------------

resource "azurerm_role_assignment" "foundry_openai_user_workload" {
  scope                            = data.azapi_resource.foundry_account.id
  role_definition_name             = "Cognitive Services OpenAI User"
  principal_id                     = azurerm_user_assigned_identity.workload.principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "foundry_cognitive_user_workload" {
  scope                            = data.azapi_resource.foundry_account.id
  role_definition_name             = "Cognitive Services User"
  principal_id                     = azurerm_user_assigned_identity.workload.principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "foundry_speech_user_workload" {
  scope                            = data.azapi_resource.foundry_account.id
  role_definition_name             = "Cognitive Services Speech User"
  principal_id                     = azurerm_user_assigned_identity.workload.principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "foundry_decision_invoke_workload" {
  scope                            = data.azapi_resource.foundry_account.id
  role_definition_id               = azurerm_role_definition.decision_model_invoke.role_definition_resource_id
  principal_id                     = azurerm_user_assigned_identity.workload.principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "foundry_openai_user_project" {
  scope                            = data.azapi_resource.foundry_account.id
  role_definition_name             = "Cognitive Services OpenAI User"
  principal_id                     = azapi_resource.foundry_project.identity[0].principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "foundry_cognitive_user_project" {
  scope                            = data.azapi_resource.foundry_account.id
  role_definition_name             = "Cognitive Services User"
  principal_id                     = azapi_resource.foundry_project.identity[0].principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "foundry_speech_user_project" {
  scope                            = data.azapi_resource.foundry_account.id
  role_definition_name             = "Cognitive Services Speech User"
  principal_id                     = azapi_resource.foundry_project.identity[0].principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "foundry_decision_invoke_project" {
  scope                            = data.azapi_resource.foundry_account.id
  role_definition_id               = azurerm_role_definition.decision_model_invoke.role_definition_resource_id
  principal_id                     = azapi_resource.foundry_project.identity[0].principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "foundry_openai_user_hosted_agents" {
  for_each = var.hosted_agent_identities

  scope                            = data.azapi_resource.foundry_account.id
  role_definition_name             = "Cognitive Services OpenAI User"
  principal_id                     = each.value
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "foundry_cognitive_user_hosted_agents" {
  for_each = var.hosted_agent_identities

  scope                            = data.azapi_resource.foundry_account.id
  role_definition_name             = "Cognitive Services User"
  principal_id                     = each.value
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "foundry_speech_user_hosted_agents" {
  for_each = var.hosted_agent_identities

  scope                            = data.azapi_resource.foundry_account.id
  role_definition_name             = "Cognitive Services Speech User"
  principal_id                     = each.value
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "foundry_decision_invoke_hosted_agents" {
  for_each = var.hosted_agent_identities

  scope                            = data.azapi_resource.foundry_account.id
  role_definition_id               = azurerm_role_definition.decision_model_invoke.role_definition_resource_id
  principal_id                     = each.value
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

# ---------------------------------------------------------------------------
# Foundry Project RBAC (Foundry User, Project Manager, Agent Consumer)
# ---------------------------------------------------------------------------

resource "azurerm_role_assignment" "foundry_user_workload" {
  scope                            = azapi_resource.foundry_project.id
  role_definition_id               = local.foundry_user_role_id
  principal_id                     = azurerm_user_assigned_identity.workload.principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "foundry_agent_consumer_workload" {
  scope                            = azapi_resource.foundry_project.id
  role_definition_id               = local.foundry_agent_consumer_role_id
  principal_id                     = azurerm_user_assigned_identity.workload.principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "foundry_user_project_mi" {
  scope                            = azapi_resource.foundry_project.id
  role_definition_id               = local.foundry_user_role_id
  principal_id                     = azapi_resource.foundry_project.identity[0].principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "foundry_user_hosted_agents" {
  for_each = var.hosted_agent_identities

  scope                            = azapi_resource.foundry_project.id
  role_definition_id               = local.foundry_user_role_id
  principal_id                     = each.value
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "foundry_user_operator" {
  count = local.has_operator_principal ? 1 : 0

  scope              = azapi_resource.foundry_project.id
  role_definition_id = local.foundry_user_role_id
  principal_id       = var.operator_principal_object_id
}

resource "azurerm_role_assignment" "foundry_project_manager_operator" {
  count = local.has_operator_principal ? 1 : 0

  scope              = azapi_resource.foundry_project.id
  role_definition_id = local.foundry_project_manager_role_id
  principal_id       = var.operator_principal_object_id
}

# ---------------------------------------------------------------------------
# Foundry IQ (Azure AI Search) RBAC
# ---------------------------------------------------------------------------

resource "azurerm_role_assignment" "search_index_data_workload" {
  scope                            = data.azurerm_search_service.shared.id
  role_definition_name             = "Search Index Data Contributor"
  principal_id                     = azurerm_user_assigned_identity.workload.principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "search_service_contributor_workload" {
  scope                            = data.azurerm_search_service.shared.id
  role_definition_name             = "Search Service Contributor"
  principal_id                     = azurerm_user_assigned_identity.workload.principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "search_index_data_project" {
  scope                            = data.azurerm_search_service.shared.id
  role_definition_name             = "Search Index Data Contributor"
  principal_id                     = azapi_resource.foundry_project.identity[0].principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "search_service_contributor_project" {
  scope                            = data.azurerm_search_service.shared.id
  role_definition_name             = "Search Service Contributor"
  principal_id                     = azapi_resource.foundry_project.identity[0].principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "search_index_data_hosted_agents" {
  for_each = var.hosted_agent_identities

  scope                            = data.azurerm_search_service.shared.id
  role_definition_name             = "Search Index Data Contributor"
  principal_id                     = each.value
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "search_service_contributor_hosted_agents" {
  for_each = var.hosted_agent_identities

  scope                            = data.azurerm_search_service.shared.id
  role_definition_name             = "Search Service Contributor"
  principal_id                     = each.value
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

# ---------------------------------------------------------------------------
# Key Vault RBAC (Workload & Web UAMIs)
# ---------------------------------------------------------------------------

# The web identity reads one secret (its Entra client secret), and only when Key Vault holds it.
resource "azurerm_role_assignment" "key_vault_secret_user_web" {
  count = local.entra_auth_use_kv_secret ? 1 : 0

  scope                            = "${data.azurerm_key_vault.shared.id}/secrets/${local.entra_auth_kv_secret_name}"
  role_definition_name             = "Key Vault Secrets User"
  principal_id                     = azurerm_user_assigned_identity.web.principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "key_vault_secrets_user_workload" {
  scope                            = data.azurerm_key_vault.shared.id
  role_definition_name             = "Key Vault Secrets User"
  principal_id                     = azurerm_user_assigned_identity.workload.principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

# ---------------------------------------------------------------------------
# Application Insights RBAC (Optional — Microsoft Foundry Tracing)
# ---------------------------------------------------------------------------

resource "azurerm_role_assignment" "app_insights_metrics_workload" {
  count = local.has_app_insights ? 1 : 0

  scope                            = data.azurerm_application_insights.shared[0].id
  role_definition_name             = "Monitoring Metrics Publisher"
  principal_id                     = azurerm_user_assigned_identity.workload.principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "app_insights_metrics_project" {
  count = local.has_app_insights ? 1 : 0

  scope                            = data.azurerm_application_insights.shared[0].id
  role_definition_name             = "Monitoring Metrics Publisher"
  principal_id                     = azapi_resource.foundry_project.identity[0].principal_id
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "app_insights_metrics_hosted_agents" {
  for_each = local.has_app_insights ? var.hosted_agent_identities : {}

  scope                            = data.azurerm_application_insights.shared[0].id
  role_definition_name             = "Monitoring Metrics Publisher"
  principal_id                     = each.value
  principal_type                   = "ServicePrincipal"
  skip_service_principal_aad_check = true
}
