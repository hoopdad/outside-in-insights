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
    [ValidateSet('EntraApp', 'Plan', 'Terraform', 'Verify', 'All')][string]$Step = 'Plan',
    [string]$AzureConfigDir = '',
    [string]$TfVarsFile = (Join-Path $PSScriptRoot '..\infra\terraform.tfvars'),
    [string]$EntraAppDisplayName = 'outside-in-insights-web',
    [string]$WebFqdn = '',
    [string]$KeyVaultName = '',
    [switch]$RotateEntraSecret,
    [switch]$SkipEntraApp,
    [switch]$AutoApprove
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$InfraDir = Join-Path $RepoRoot 'infra'
$EntraAppScript = Join-Path $PSScriptRoot 'New-OutsideInEntraApp.ps1'

if (-not (Test-Path -LiteralPath $TfVarsFile -PathType Leaf)) {
    throw "Missing gitignored tfvars file: $TfVarsFile. Copy infra/terraform.tfvars.example and populate locally."
}

function Test-EntraAuthConfigured {
    param([Parameter(Mandatory)][string]$Path, [switch]$ApiOnly)
    $lines = @(Get-Content -LiteralPath $Path)
    $extract = {
        param([string]$Key)
        $pattern = '^\s*' + [regex]::Escape($Key) + '\s*=\s*"((?:[^"\\]|\\.)*)"'
        foreach ($line in $lines) {
            if ($line -match '^\s*#') { continue }
            if ($line -match $pattern) {
                $v = $Matches[1].Trim()
                if (-not [string]::IsNullOrWhiteSpace($v) -and $v -notmatch '^<.*>$') {
                    return $true
                }
            }
        }
        return $false
    }
    if ($ApiOnly) { return (& $extract 'entra_api_auth_client_id') }
    $hasTenant = & $extract 'entra_auth_tenant_id'
    $hasClient = & $extract 'entra_auth_client_id'
    $hasSecret = (& $extract 'entra_auth_client_secret_kv_uri') -or (& $extract 'entra_auth_client_secret')
    return ($hasTenant -and $hasClient -and $hasSecret)
}

$oldAzConfig = $env:AZURE_CONFIG_DIR
$oldDynamic = $env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL
try {
    if ($AzureConfigDir) {
        $env:AZURE_CONFIG_DIR = $AzureConfigDir
    }
    $env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL = 'no'

    $entraAlreadyConfigured = Test-EntraAuthConfigured -Path $TfVarsFile
    $shouldRunEntraApp = ($Step -eq 'EntraApp') -or (
        -not $SkipEntraApp -and (
            $Step -eq 'All' -or
            ($Step -in @('Plan', 'Terraform') -and (-not $entraAlreadyConfigured -or $RotateEntraSecret))
        )
    )

    $shouldRunApiAppOnly = -not $shouldRunEntraApp -and -not $SkipEntraApp -and
        $Step -in @('Plan', 'Terraform') -and -not (Test-EntraAuthConfigured -Path $TfVarsFile -ApiOnly)

    if ($shouldRunEntraApp -or $shouldRunApiAppOnly) {
        if (-not (Test-Path -LiteralPath $EntraAppScript -PathType Leaf)) {
            throw "Missing Entra App Registration pre-deploy script: $EntraAppScript"
        }
        $entraParams = @{
            DisplayName = $EntraAppDisplayName
            TfVarsFile  = $TfVarsFile
        }
        if ($AzureConfigDir) { $entraParams['AzureConfigDir'] = $AzureConfigDir }
        if ($WebFqdn) { $entraParams['WebFqdn'] = $WebFqdn }
        if ($KeyVaultName) { $entraParams['KeyVaultName'] = $KeyVaultName }
        if ($RotateEntraSecret) { $entraParams['RotateSecret'] = $true }
        if ($shouldRunApiAppOnly) { $entraParams['ApiOnly'] = $true }

        Write-Host '=== PRE-DEPLOY: Microsoft Entra ID App Registration ===' -ForegroundColor Cyan
        $entraMeta = & $EntraAppScript @entraParams
        $entraMeta | Format-List
    }

    if ($Step -eq 'EntraApp') {
        return
    }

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
    if ([string]::IsNullOrEmpty($oldAzConfig)) {
        Remove-Item Env:AZURE_CONFIG_DIR -ErrorAction SilentlyContinue
    }
    else {
        $env:AZURE_CONFIG_DIR = $oldAzConfig
    }
    if ([string]::IsNullOrEmpty($oldDynamic)) {
        Remove-Item Env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL -ErrorAction SilentlyContinue
    }
    else {
        $env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL = $oldDynamic
    }
}
