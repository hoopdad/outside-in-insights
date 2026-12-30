output "resource_group_name" {
  description = "Workload resource group name."
  value       = azurerm_resource_group.this.name
}

output "workload_identity_id" {
  description = "Resource ID of the workload user-assigned managed identity."
  value       = azurerm_user_assigned_identity.workload.id
}

output "workload_identity_client_id" {
  description = "Entra ID client ID of the workload user-assigned managed identity."
  value       = azurerm_user_assigned_identity.workload.client_id
}

output "workload_identity_principal_id" {
  description = "Entra ID principal (object) ID of the workload user-assigned managed identity."
  value       = azurerm_user_assigned_identity.workload.principal_id
}

output "web_identity_client_id" {
  description = "Entra ID client ID of the web user-assigned managed identity, the only caller outside-in-api accepts."
  value       = azurerm_user_assigned_identity.web.client_id
}

output "web_identity_principal_id" {
  description = "Entra ID principal (object) ID of the web user-assigned managed identity."
  value       = azurerm_user_assigned_identity.web.principal_id
}

output "foundry_project_id" {
  description = "ARM resource ID of the Outside-in Insights Microsoft Foundry project."
  value       = azapi_resource.foundry_project.id
}

output "foundry_project_endpoint" {
  description = "Data-plane endpoint of the Outside-in Insights Microsoft Foundry project."
  value       = local.foundry_project_endpoint
}

output "foundry_speech_endpoint" {
  description = "Data-plane endpoint of the shared Microsoft Foundry account used for Speech TTS over Private Link."
  value       = local.foundry_speech_endpoint
}

output "foundry_project_principal_id" {
  description = "System-assigned managed identity principal ID of the Foundry project."
  value       = azapi_resource.foundry_project.identity[0].principal_id
}

output "storage_container_name" {
  description = "Blob container name created on the shared Storage Account."
  value       = azapi_resource.storage_container.name
}

output "web_app_name" {
  description = "Azure Container App name for the web SPA and same-origin API reverse proxy."
  value       = azurerm_container_app.web.name
}

output "web_fqdn" {
  description = "VNet-private HTTPS FQDN of the web Container App."
  value       = azurerm_container_app.web.ingress[0].fqdn
}

output "web_origin" {
  description = "HTTPS origin URL for the private web Container App."
  value       = "https://${azurerm_container_app.web.ingress[0].fqdn}"
}

output "web_entra_auth_enabled" {
  description = "Whether Microsoft Entra ID built-in authentication is enforced on the web Container App."
  value       = var.require_entra_auth
}

output "web_entra_redirect_uri" {
  description = "Microsoft Entra ID OAuth2/OIDC callback redirect URI for outside-in-web built-in authentication."
  value       = "https://${azurerm_container_app.web.ingress[0].fqdn}/.auth/login/aad/callback"
}

output "web_entra_client_id" {
  description = "Non-secret Microsoft Entra ID Application (client) ID configured on outside-in-web."
  value       = local.entra_auth_client_id_clean
}

output "api_app_name" {
  description = "Azure Container App name for the internal-only FastAPI/MAF backend."
  value       = azurerm_container_app.api.name
}

output "api_fqdn" {
  description = "Environment-internal FQDN of the API Container App."
  value       = azurerm_container_app.api.ingress[0].fqdn
}

output "api_entra_client_id" {
  description = "Non-secret Microsoft Entra ID Application (client) ID that outside-in-api requires as its token audience."
  value       = local.entra_api_auth_client_id_clean
}

output "aca_environment_domain" {
  description = "Default domain suffix of the shared internal Container Apps Environment."
  value       = data.azurerm_container_app_environment.shared.default_domain
}

output "aca_environment_static_ip" {
  description = "Private VNet static IP address of the shared internal Container Apps Environment."
  value       = data.azurerm_container_app_environment.shared.static_ip_address
}

output "foundry_tracing_enabled" {
  description = "Whether OpenTelemetry GenAI tracing to the Microsoft Foundry project's connected Application Insights resource is enabled."
  value       = var.enable_foundry_tracing
}
