# ---------------------------------------------------------------------------
# Reference-Only Optional Azure Static Web App (DISABLED BY DEFAULT)
# ---------------------------------------------------------------------------
# The recommended deployment uses an internal Azure Container Apps Environment
# (`apps.tf`), which needs ZERO Public IPs, enforces Entra ID built-in auth via
# `azapi_resource.web_auth_config`, and avoids public-endpoint Policy exemptions.
#
# This file is retained strictly as an architecture reference (ADR-001) to show
# how an Azure Static Web App would be declared if a public SWA variant were
# ever required under strict enterprise Azure Policy governance.
#
# SECURITY REQUIREMENT (No Unauthenticated Web Apps):
# If `enable_public_swa_reference` is ever set to `true`, the SWA MUST ALSO be
# configured with Microsoft Entra ID authentication (Standard tier custom auth
# in `staticwebapp.config.json` with `azureActiveDirectory` + authenticated route
# rules, SWA app settings for the Entra App Registration client ID/secret, and
# redirect URI `https://<swa-hostname>/.auth/login/aad/callback` registered via
# `scripts/New-OutsideInEntraApp.ps1`).
# ---------------------------------------------------------------------------

locals {
  swa_tags = merge(
    var.tags,
    var.apply_security_control_ignore_tag ? {
      SecurityControl = "Ignore"
    } : {}
  )

  reference_public_ip_tags = {
    FirstPartyUsage = var.public_ip_first_party_tag
  }
}

resource "azurerm_static_web_app" "reference" {
  count = var.enable_public_swa_reference ? 1 : 0

  name                          = "${var.name_prefix}-swa"
  resource_group_name           = azurerm_resource_group.this.name
  location                      = var.swa_location
  sku_tier                      = "Standard"
  sku_size                      = "Standard"
  public_network_access_enabled = var.apply_security_control_ignore_tag
  tags                          = local.swa_tags

  lifecycle {
    precondition {
      condition     = !var.require_entra_auth || (local.entra_auth_has_tenant_id && local.entra_auth_has_client_id && local.entra_auth_has_secret)
      error_message = "No unauthenticated web apps are allowed. Configure Microsoft Entra ID authentication via scripts/New-OutsideInEntraApp.ps1 before enabling the reference Static Web App."
    }
  }
}
