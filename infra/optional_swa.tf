# ---------------------------------------------------------------------------
# Reference-Only Optional Azure Static Web App (DISABLED BY DEFAULT)
# ---------------------------------------------------------------------------
# The recommended deployment for the Sweden Central zero-trust lab uses the
# existing internal Azure Container Apps Environment (`apps.tf`), which needs
# ZERO Public IPs and ZERO temporary policy exception tags.
#
# This file is retained strictly as an architecture reference (ADR-001) to show
# how an Azure Static Web App with Private Link or the temporary 14-day MCAPS
# managed-environment tag (`SecurityControl = "Ignore"`) would be declared if
# a public Static Web App deployment were ever required.
#
# Notes on governance controls documented in docs/ARCHITECTURE.md:
# - `SecurityControl = "Ignore"` is a temporary 14-day relaxation tag that is
#   automatically removed by managed-environment governance after 14 days; it
#   is NOT a permanent Azure Policy exemption.
# - If a Public IP (`azurerm_public_ip`) is ever provisioned for a public
#   frontend/gateway, it must carry the immutable creation-time IP tag:
#     ip_tags = { FirstPartyUsage = var.public_ip_first_party_tag } # "/Unprivileged"
#   to satisfy SFI-NS2.1 / `cps-require-publicip-firstpartyusage-tag`.
# ---------------------------------------------------------------------------

locals {
  swa_tags = merge(
    var.tags,
    var.apply_security_control_ignore_tag ? {
      # Temporary 14-day managed-environment exception tag; auto-expires after 14 days.
      SecurityControl = "Ignore"
    } : {}
  )

  # Reference IP tag map required at creation time on any azurerm_public_ip
  # under SFI-NS2.1 / cps-require-publicip-firstpartyusage-tag.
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
