data "azurerm_client_config" "current" {}

data "azurerm_container_registry" "shared" {
  name                = var.acr_name
  resource_group_name = var.acr_resource_group_name
}

data "azurerm_storage_account" "shared" {
  name                = var.storage_account_name
  resource_group_name = var.storage_resource_group_name
}

data "azurerm_key_vault" "shared" {
  name                = var.key_vault_name
  resource_group_name = var.key_vault_resource_group_name
}

data "azurerm_search_service" "shared" {
  name                = var.search_service_name
  resource_group_name = var.search_resource_group_name
}

data "azurerm_container_app_environment" "shared" {
  name                = var.aca_environment_name
  resource_group_name = var.aca_environment_resource_group_name
}

data "azapi_resource" "foundry_account" {
  type                   = "Microsoft.CognitiveServices/accounts@2025-06-01"
  name                   = var.foundry_account_name
  parent_id              = "/subscriptions/${var.subscription_id}/resourceGroups/${var.foundry_resource_group_name}"
  response_export_values = ["properties.endpoint", "properties.endpoints", "identity.principalId"]
}

data "azurerm_application_insights" "shared" {
  count = local.has_app_insights ? 1 : 0

  name                = var.app_insights_name
  resource_group_name = local.app_insights_rg_name
}
