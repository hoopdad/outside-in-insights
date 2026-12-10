# ---------------------------------------------------------------------------
# Reference-Only Optional Azure Static Web App (DISABLED BY DEFAULT)
# ---------------------------------------------------------------------------
# The recommended deployment uses an internal Azure Container Apps Environment
# (`apps.tf`), which needs ZERO Public IPs and avoids public-endpoint Azure
# Policy exemptions.
#
# This file is retained strictly as an architecture reference (ADR-001) to show
# how an Azure Static Web App would be declared if a public SWA variant were
# ever required under strict enterprise Azure Policy governance.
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
}
