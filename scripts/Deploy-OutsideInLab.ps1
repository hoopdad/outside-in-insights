#Requires -Version 7.2
<#
.SYNOPSIS
    Local operator deployment script for Outside-in Insights into a private Azure lab environment.
.DESCRIPTION
    Reads all environment-specific settings from gitignored `.env` and `infra/terraform.tfvars`.
    Never embeds subscription IDs, private IPs, resource names, or secrets in repository source.
#>
[CmdletBinding()]
param(
    [ValidateSet('Plan', 'Terraform', 'Verify', 'All')][string]$Step = 'Plan',
    [string]$AzureConfigDir = '',
    [string]$TfVarsFile = (Join-Path $PSScriptRoot '..\infra\terraform.tfvars'),
    [switch]$AutoApprove
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$InfraDir = Join-Path $RepoRoot 'infra'

if (-not (Test-Path -LiteralPath $TfVarsFile -PathType Leaf)) {
    throw "Missing gitignored tfvars file: $TfVarsFile. Copy infra/terraform.tfvars.example and populate locally."
}

$oldAzConfig = $env:AZURE_CONFIG_DIR
$oldDynamic = $env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL
try {
    if ($AzureConfigDir) {
        $env:AZURE_CONFIG_DIR = $AzureConfigDir
    }
    $env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL = 'no'

    Push-Location $InfraDir
    try {
        terraform init -input=false
        if ($LASTEXITCODE -ne 0) { throw "terraform init failed ($LASTEXITCODE)" }

        if ($Step -in @('Plan', 'All')) {
            terraform plan -var-file="$TfVarsFile" -out=tfplan -input=false
            if ($LASTEXITCODE -ne 0) { throw "terraform plan failed ($LASTEXITCODE)" }
        }

        if ($Step -in @('Terraform', 'All')) {
            if ($Step -eq 'Terraform' -or -not (Test-Path -LiteralPath 'tfplan')) {
                terraform plan -var-file="$TfVarsFile" -out=tfplan -input=false
                if ($LASTEXITCODE -ne 0) { throw "terraform plan failed ($LASTEXITCODE)" }
            }
            if ($AutoApprove) {
                terraform apply -input=false tfplan
            }
            else {
                terraform apply tfplan
            }
            if ($LASTEXITCODE -ne 0) { throw "terraform apply failed ($LASTEXITCODE)" }
        }

        if ($Step -in @('Verify', 'All')) {
            terraform output -json | ConvertFrom-Json | Format-List
        }
    }
    finally {
        Pop-Location
    }
}
finally {
    $env:AZURE_CONFIG_DIR = $oldAzConfig
    $env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL = $oldDynamic
}
