#Requires -Version 7.2
<#
.SYNOPSIS
    Idempotently creates or updates the single-tenant Microsoft Entra ID App Registrations
    used for built-in authentication (Easy Auth) on the Outside-in Insights web and API Container Apps.
.DESCRIPTION
    Run this script BEFORE `terraform plan` / `terraform apply` so no unauthenticated web app
    is ever deployed. The script:
      1. Validates the active Azure CLI login (never auto-logs in or switches accounts).
      2. Resolves the web Container App FQDN (from -WebFqdn, Terraform output, or the ACA environment).
      3. Creates or idempotently updates a single-tenant (AzureADMyOrg) App Registration with
         ID token issuance enabled, callback redirect URI `https://<web-fqdn>/.auth/login/aad/callback`,
         Application ID URI `api://<app-id>`, Microsoft Graph delegated `User.Read`, and Service Principal.
      4. Creates or rotates a client secret ONLY when missing or when -RotateSecret is specified.
      5. Stores the secret in Azure Key Vault when reachable (writing only the versionless secret URI
         to gitignored `infra/terraform.tfvars`), or falls back cleanly to gitignored `infra/terraform.tfvars`
         when Key Vault has public network access disabled and is unreachable from this workstation.
      6. NEVER prints, logs, or returns the client secret value.
      7. Creates or updates a second single-tenant App Registration that is only a token audience for
         outside-in-api. It has no secret, no redirect URI and no permissions; the web Container App's
         managed identity requests tokens for it.
    Pass -ApiOnly to perform step 7 alone, leaving the web App Registration and its secret untouched.
.EXAMPLE
    .\scripts\New-OutsideInEntraApp.ps1 -DryRun
.EXAMPLE
    .\scripts\New-OutsideInEntraApp.ps1 -AzureConfigDir ".\.azure-cli"
.EXAMPLE
    .\scripts\New-OutsideInEntraApp.ps1 -KeyVaultName "<your-key-vault>" -RotateSecret
.EXAMPLE
    .\scripts\New-OutsideInEntraApp.ps1 -ApiOnly
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$DisplayName = 'outside-in-insights-web',
    [string]$ApiDisplayName = 'outside-in-insights-api',
    [switch]$ApiOnly,
    [string]$WebFqdn = '',
    [string]$RedirectPath = '/.auth/login/aad/callback',
    [string]$KeyVaultName = '',
    [string]$KeyVaultSecretName = 'outside-in-entra-client-secret',
    [string]$TfVarsFile = (Join-Path $PSScriptRoot '..\infra\terraform.tfvars'),
    [switch]$SkipTfVarsUpdate,
    [switch]$SkipKeyVault,
    [string]$AzureConfigDir = '',
    [ValidateRange(1, 5)][int]$SecretLifetimeYears = 1,
    [switch]$RotateSecret,
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$InfraDir = Join-Path $RepoRoot 'infra'
$GraphResourceAppId = '00000003-0000-0000-c000-000000000000'
$GraphUserReadScopeId = 'e1fe6dd8-ba31-4d61-89e7-88639da4683d'
$IsDryRun = $DryRun.IsPresent -or $WhatIfPreference

function Test-IsPlaceholderOrEmpty {
    param([AllowNull()][string]$Value)
    if ([string]::IsNullOrWhiteSpace($Value)) { return $true }
    $trimmed = $Value.Trim()
    return ($trimmed -match '^<.*>$')
}

function Get-PropValue {
    param(
        [AllowNull()][object]$Object,
        [Parameter(Mandatory)][string]$Name
    )
    if ($null -eq $Object) { return $null }
    $prop = $Object.PSObject.Properties[$Name]
    if ($null -eq $prop) { return $null }
    return $prop.Value
}

function Get-TfVarsStringValue {
    param(
        [string[]]$Lines,
        [Parameter(Mandatory)][string]$Key
    )
    $pattern = '^\s*' + [regex]::Escape($Key) + '\s*=\s*"((?:[^"\\]|\\.)*)"'
    foreach ($line in $Lines) {
        if ($line -match '^\s*#') { continue }
        if ($line -match $pattern) {
            return ($Matches[1] -replace '\\"', '"' -replace '\\\\', '\')
        }
    }
    return $null
}

function ConvertTo-HclQuotedString {
    param([Parameter(Mandatory)][string]$Value)
    $escaped = $Value.Replace('\', '\\').Replace('"', '\"').Replace('${', '$${').Replace('%{', '%%{')
    return '"' + $escaped + '"'
}

function Test-TcpReachable {
    param(
        [Parameter(Mandatory)][string]$HostName,
        [int]$Port = 443,
        [int]$TimeoutMs = 4000
    )
    $client = $null
    try {
        $client = [System.Net.Sockets.TcpClient]::new()
        $async = $client.BeginConnect($HostName, $Port, $null, $null)
        if (-not $async.AsyncWaitHandle.WaitOne($TimeoutMs, $false)) {
            return $false
        }
        $client.EndConnect($async)
        return $true
    }
    catch {
        return $false
    }
    finally {
        if ($null -ne $client) {
            $client.Dispose()
        }
    }
}

function Assert-FileNotTrackedByGit {
    param([Parameter(Mandatory)][string]$Path)
    Push-Location $RepoRoot
    try {
        $fullPath = [System.IO.Path]::GetFullPath($Path)
        $relPath = [System.IO.Path]::GetRelativePath($RepoRoot, $fullPath)
        if (-not $relPath.StartsWith('..')) {
            $gitOut = & git ls-files --error-unmatch -- $relPath 2>$null
            if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace(($gitOut | Out-String))) {
                throw "Refusing to write Entra auth configuration to git-tracked file '$relPath'. Use a gitignored tfvars file such as infra/terraform.tfvars."
            }
        }
    }
    finally {
        Pop-Location
    }
}

function Set-TfVarsEntries {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][System.Collections.Specialized.OrderedDictionary]$Entries
    )

    Assert-FileNotTrackedByGit -Path $Path

    $existingLines = [System.Collections.Generic.List[string]]::new()
    if (Test-Path -LiteralPath $Path -PathType Leaf) {
        foreach ($line in @(Get-Content -LiteralPath $Path)) {
            $existingLines.Add($line)
        }
    }

    $unmatched = [System.Collections.Generic.List[string]]::new()
    foreach ($key in $Entries.Keys) {
        $rendered = "$key = $($Entries[$key])"
        $pattern = '^\s*' + [regex]::Escape($key) + '\s*='
        $replaced = $false
        for ($i = 0; $i -lt $existingLines.Count; $i++) {
            if ($existingLines[$i] -match '^\s*#') { continue }
            if ($existingLines[$i] -match $pattern) {
                $existingLines[$i] = $rendered
                $replaced = $true
                break
            }
        }
        if (-not $replaced) {
            $unmatched.Add($rendered)
        }
    }

    if ($unmatched.Count -gt 0) {
        if ($existingLines.Count -gt 0 -and -not [string]::IsNullOrWhiteSpace($existingLines[$existingLines.Count - 1])) {
            $existingLines.Add('')
        }
        $hasHeader = $existingLines | Where-Object { $_ -match 'Microsoft Entra ID Authentication' } | Select-Object -First 1
        if (-not $hasHeader) {
            $existingLines.Add('# Microsoft Entra ID Authentication (ACA Easy Auth - managed by scripts/New-OutsideInEntraApp.ps1)')
        }
        foreach ($line in $unmatched) {
            $existingLines.Add($line)
        }
    }

    $parentDir = Split-Path -Path $Path -Parent
    if ($parentDir -and -not (Test-Path -LiteralPath $parentDir -PathType Container)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }

    $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
    [System.IO.File]::WriteAllLines($Path, $existingLines, $utf8NoBom)

    $tfCmd = Get-Command terraform -ErrorAction SilentlyContinue
    if ($tfCmd) {
        $prevPref = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try {
            & terraform fmt $Path 2>$null | Out-Null
        }
        finally {
            $ErrorActionPreference = $prevPref
        }
    }
}

function Split-NativeOutput {
    param([object[]]$RawOutput)
    $stdout = [System.Collections.Generic.List[string]]::new()
    $stderr = [System.Collections.Generic.List[string]]::new()
    foreach ($item in @($RawOutput)) {
        if ($null -eq $item) { continue }
        if ($item -is [System.Management.Automation.ErrorRecord]) {
            $stderr.Add($item.ToString())
        }
        else {
            $stdout.Add([string]$item)
        }
    }
    return [pscustomobject]@{
        Stdout = ($stdout -join "`n").Trim()
        Stderr = ($stderr -join "`n").Trim()
    }
}

function Invoke-AzJson {
    param(
        [Parameter(Mandatory)][string[]]$Arguments,
        [switch]$AllowNotFound
    )
    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $raw = & az @Arguments --only-show-errors -o json 2>&1
        $exitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $prevPref
    }
    $split = Split-NativeOutput -RawOutput $raw
    if ($exitCode -ne 0) {
        $errText = if ($split.Stderr) { $split.Stderr } else { $split.Stdout }
        if ($AllowNotFound -and ($errText -match 'ResourceNotFound|Request_ResourceNotFound|does not exist|Not Found')) {
            return $null
        }
        throw "Azure CLI command failed (exit $exitCode): az $($Arguments[0..([Math]::Min(3, $Arguments.Count - 1))] -join ' ') ...`n$errText"
    }
    if ([string]::IsNullOrWhiteSpace($split.Stdout)) { return $null }
    return ($split.Stdout | ConvertFrom-Json)
}

function Resolve-WebFqdn {
    param(
        [string]$ExplicitFqdn,
        [string[]]$TfVarsLines,
        [Parameter(Mandatory)][string]$SubscriptionId
    )
    $candidate = $ExplicitFqdn

    if ([string]::IsNullOrWhiteSpace($candidate)) {
        $tfStatePath = Join-Path $InfraDir 'terraform.tfstate'
        $tfCmd = Get-Command terraform -ErrorAction SilentlyContinue
        if ($tfCmd -and (Test-Path -LiteralPath $tfStatePath -PathType Leaf)) {
            Push-Location $InfraDir
            try {
                $tfWebFqdn = (& terraform output -raw web_fqdn 2>$null | Out-String).Trim()
                if ($LASTEXITCODE -eq 0 -and -not (Test-IsPlaceholderOrEmpty $tfWebFqdn)) {
                    $candidate = $tfWebFqdn
                }
                else {
                    $tfDomain = (& terraform output -raw aca_environment_domain 2>$null | Out-String).Trim()
                    if ($LASTEXITCODE -eq 0 -and -not (Test-IsPlaceholderOrEmpty $tfDomain)) {
                        $prefix = Get-TfVarsStringValue -Lines $TfVarsLines -Key 'name_prefix'
                        if (Test-IsPlaceholderOrEmpty $prefix) { $prefix = 'outside-in' }
                        $candidate = "$prefix-web.$tfDomain"
                    }
                }
            }
            finally {
                Pop-Location
            }
        }
    }

    if ([string]::IsNullOrWhiteSpace($candidate)) {
        $acaRg = Get-TfVarsStringValue -Lines $TfVarsLines -Key 'aca_environment_resource_group_name'
        $acaName = Get-TfVarsStringValue -Lines $TfVarsLines -Key 'aca_environment_name'
        $prefix = Get-TfVarsStringValue -Lines $TfVarsLines -Key 'name_prefix'
        if (Test-IsPlaceholderOrEmpty $prefix) { $prefix = 'outside-in' }

        if (-not (Test-IsPlaceholderOrEmpty $acaRg) -and -not (Test-IsPlaceholderOrEmpty $acaName)) {
            $url = "https://management.azure.com/subscriptions/$SubscriptionId/resourceGroups/$acaRg/providers/Microsoft.App/managedEnvironments/$acaName`?api-version=2024-03-01"
            $envDomain = (& az rest --method GET --url $url --query properties.defaultDomain -o tsv --only-show-errors 2>$null | Out-String).Trim()
            if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($envDomain)) {
                $candidate = "$prefix-web.$envDomain"
            }
        }
    }

    if ([string]::IsNullOrWhiteSpace($candidate)) {
        throw "Could not determine web Container App FQDN. Pass -WebFqdn '<app>.<env-domain>' or configure aca_environment_name / aca_environment_resource_group_name in '$TfVarsFile'."
    }

    $normalized = $candidate.Trim() -replace '^https?://', ''
    $normalized = ($normalized -split '/')[0].TrimEnd('/')
    if (Test-IsPlaceholderOrEmpty $normalized) {
        throw "Resolved WebFqdn '$candidate' is empty or a placeholder. Supply a valid FQDN via -WebFqdn."
    }
    return $normalized
}

function Set-ApiAppRegistration {
    <# Creates or updates the secretless App Registration outside-in-api uses as its token audience. #>
    param(
        [Parameter(Mandatory)][string]$Name,
        [Parameter(Mandatory)][string]$TenantId,
        [string[]]$TfVarsLines = @()
    )
    $configuredId = Get-TfVarsStringValue -Lines $TfVarsLines -Key 'entra_api_auth_client_id'
    $configuredTenant = Get-TfVarsStringValue -Lines $TfVarsLines -Key 'entra_auth_tenant_id'
    if (-not (Test-IsPlaceholderOrEmpty $configuredTenant) -and $configuredTenant -ne $TenantId) {
        throw "The active Azure CLI tenant does not match entra_auth_tenant_id in '$TfVarsFile'."
    }

    $app = $null
    if (-not (Test-IsPlaceholderOrEmpty $configuredId)) {
        $app = Invoke-AzJson -Arguments @('ad', 'app', 'show', '--id', $configuredId) -AllowNotFound
        if ($null -eq $app) {
            throw "Configured entra_api_auth_client_id '$configuredId' from '$TfVarsFile' was not found in Entra tenant '$TenantId'. Clear or update it before retrying."
        }
    }
    else {
        $found = @(Invoke-AzJson -Arguments @('ad', 'app', 'list', '--display-name', $Name) | Where-Object { $_.displayName -eq $Name })
        if ($found.Count -gt 1) {
            throw "Multiple Entra App Registrations matched display name '$Name'. Resolve duplicates or set entra_api_auth_client_id explicitly in '$TfVarsFile'."
        }
        if ($found.Count -eq 1) { $app = $found[0] }
    }

    if ($null -eq $app) {
        if ($IsDryRun) {
            Write-Host "[DryRun] Would create secretless single-tenant API App Registration '$Name' and set entra_api_auth_client_id." -ForegroundColor Yellow
            return $null
        }
        $app = Invoke-AzJson -Arguments @(
            'ad', 'app', 'create', '--display-name', $Name,
            '--sign-in-audience', 'AzureADMyOrg', '--requested-access-token-version', '2'
        )
        Write-Host "Created API App Registration '$Name' (appId=$($app.appId))." -ForegroundColor Green
    }

    $apiAppId = [string]$app.appId
    $audience = "api://$apiAppId"
    $tokenVersion = Get-PropValue -Object (Get-PropValue -Object $app -Name 'api') -Name 'requestedAccessTokenVersion'
    $identifierUris = @(Get-PropValue -Object $app -Name 'identifierUris' | Where-Object { $_ })
    if ($app.signInAudience -ne 'AzureADMyOrg' -or $tokenVersion -ne 2 -or $identifierUris -notcontains $audience) {
        if ($IsDryRun) {
            Write-Host "[DryRun] Would update API App Registration '$Name' ($apiAppId) audience and token version." -ForegroundColor Yellow
        }
        else {
            # A new registration can take a few seconds to become updatable.
            for ($attempt = 1; $attempt -le 5; $attempt++) {
                & az ad app update --id $apiAppId --sign-in-audience AzureADMyOrg --requested-access-token-version 2 `
                    --identifier-uris @(@($identifierUris) + $audience | Select-Object -Unique) --only-show-errors | Out-Null
                if ($LASTEXITCODE -eq 0) { break }
                if ($attempt -eq 5) { throw "Failed updating API App Registration '$apiAppId' (exit $LASTEXITCODE)." }
                Start-Sleep -Seconds 5
            }
            Write-Host "Configured API App Registration '$Name' audience '$audience'." -ForegroundColor Green
        }
    }

    $sp = Invoke-AzJson -Arguments @('ad', 'sp', 'show', '--id', $apiAppId) -AllowNotFound
    if ($null -eq $sp) {
        if ($IsDryRun) {
            Write-Host "[DryRun] Would create Service Principal for API app '$apiAppId'." -ForegroundColor Yellow
        }
        else {
            for ($attempt = 1; $attempt -le 5; $attempt++) {
                try { $sp = Invoke-AzJson -Arguments @('ad', 'sp', 'create', '--id', $apiAppId); break }
                catch {
                    if ($attempt -eq 5 -or $_.Exception.Message -notmatch 'ResourceNotFound|does not exist|does not reference a valid') { throw }
                    Start-Sleep -Seconds 5
                }
            }
            Write-Host "Created API Service Principal (objectId=$($sp.id))." -ForegroundColor Green
        }
    }

    if (-not $IsDryRun -and -not $SkipTfVarsUpdate) {
        Set-TfVarsEntries -Path $TfVarsFile -Entries ([ordered]@{
                'entra_auth_tenant_id'     = (ConvertTo-HclQuotedString -Value $TenantId)
                'entra_api_auth_client_id' = (ConvertTo-HclQuotedString -Value $apiAppId)
            })
        Write-Host "Updated gitignored '$TfVarsFile' with entra_api_auth_client_id." -ForegroundColor Green
    }
    return $apiAppId
}

$oldAzConfig = $env:AZURE_CONFIG_DIR
$oldDynamic = $env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL
$newSecret = $null

try {
    if ($AzureConfigDir) {
        if (-not (Test-Path -LiteralPath $AzureConfigDir -PathType Container)) {
            throw "Specified -AzureConfigDir does not exist: $AzureConfigDir"
        }
        $env:AZURE_CONFIG_DIR = $AzureConfigDir
    }
    $env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL = 'no'

    # 1. Verify active Azure CLI session (never auto-login or silently switch tenants/subscriptions)
    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $accountRaw = & az account show --query '{subscription:id,tenantId:tenantId,name:name}' --only-show-errors -o json 2>&1
        $accountExit = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $prevPref
    }
    $accountSplit = Split-NativeOutput -RawOutput $accountRaw
    if ($accountExit -ne 0) {
        $errDetail = if ($accountSplit.Stderr) { $accountSplit.Stderr } else { $accountSplit.Stdout }
        throw "Azure CLI is not authenticated. Run 'az login' (or pass -AzureConfigDir to an authenticated lab profile) before executing this script.`n$errDetail"
    }
    $account = $accountSplit.Stdout | ConvertFrom-Json
    if ([string]::IsNullOrWhiteSpace($account.tenantId) -or [string]::IsNullOrWhiteSpace($account.subscription)) {
        throw 'Active Azure CLI account did not return both tenantId and subscription ID.'
    }
    $tenantId = [string]$account.tenantId
    $subscriptionId = [string]$account.subscription

    # 2. Read existing gitignored tfvars (non-mutating inspection)
    $tfvarsLines = @()
    if (Test-Path -LiteralPath $TfVarsFile -PathType Leaf) {
        $tfvarsLines = @(Get-Content -LiteralPath $TfVarsFile)
    }

    if ($ApiOnly) {
        $apiAppId = Set-ApiAppRegistration -Name $ApiDisplayName -TenantId $tenantId -TfVarsLines $tfvarsLines
        [pscustomobject]@{
            ApiDisplayName = $ApiDisplayName
            ApiAppId       = $apiAppId
            TenantId       = $tenantId
            DryRun         = $IsDryRun
        }
        return
    }

    $tfvarsClientId = Get-TfVarsStringValue -Lines $tfvarsLines -Key 'entra_auth_client_id'
    $tfvarsKvUri = Get-TfVarsStringValue -Lines $tfvarsLines -Key 'entra_auth_client_secret_kv_uri'
    $tfvarsRawSecret = Get-TfVarsStringValue -Lines $tfvarsLines -Key 'entra_auth_client_secret'
    $hasExistingKvUri = -not (Test-IsPlaceholderOrEmpty $tfvarsKvUri)
    $hasExistingInlineSecret = -not (Test-IsPlaceholderOrEmpty $tfvarsRawSecret)
    $tfvarsRawSecret = $null

    $effectiveKeyVaultName = $KeyVaultName
    if ([string]::IsNullOrWhiteSpace($effectiveKeyVaultName) -and -not $SkipKeyVault) {
        $kvFromTfVars = Get-TfVarsStringValue -Lines $tfvarsLines -Key 'key_vault_name'
        if (-not (Test-IsPlaceholderOrEmpty $kvFromTfVars)) {
            $effectiveKeyVaultName = $kvFromTfVars
        }
    }

    # 3. Resolve web FQDN & redirect URI
    $resolvedFqdn = Resolve-WebFqdn -ExplicitFqdn $WebFqdn -TfVarsLines $tfvarsLines -SubscriptionId $subscriptionId
    $normalizedPath = if ($RedirectPath.StartsWith('/')) { $RedirectPath } else { "/$RedirectPath" }
    $homePageUrl = "https://$resolvedFqdn"
    $redirectUri = "$homePageUrl$normalizedPath"

    # 4. Idempotent lookup of existing App Registration
    $existingApp = $null
    if (-not (Test-IsPlaceholderOrEmpty $tfvarsClientId)) {
        $existingApp = Invoke-AzJson -Arguments @('ad', 'app', 'show', '--id', $tfvarsClientId) -AllowNotFound
        if ($null -eq $existingApp) {
            throw "Configured entra_auth_client_id '$tfvarsClientId' from '$TfVarsFile' was not found in Entra tenant '$tenantId'. Clear or update it before retrying."
        }
    }
    else {
        $candidates = @(Invoke-AzJson -Arguments @('ad', 'app', 'list', '--display-name', $DisplayName))
        $exactMatches = @($candidates | Where-Object { $_.displayName -eq $DisplayName })
        if ($exactMatches.Count -gt 1) {
            $ids = ($exactMatches | ForEach-Object { "$($_.appId) (objectId=$($_.id))" }) -join ', '
            throw "Multiple Entra App Registrations matched display name '$DisplayName': $ids. Resolve duplicates or set entra_auth_client_id explicitly in '$TfVarsFile'."
        }
        if ($exactMatches.Count -eq 1) {
            $existingApp = $exactMatches[0]
        }
    }

    $createdNewApp = $false
    $appId = $null
    $objectId = $null
    $identifierUri = $null
    $spObjectId = $null

    # 5. Create or update App Registration
    if ($null -eq $existingApp) {
        $createdNewApp = $true
        if ($IsDryRun) {
            Write-Host "[DryRun] Would create single-tenant Entra App Registration '$DisplayName' with redirect URI '$redirectUri'." -ForegroundColor Yellow
        }
        elseif ($PSCmdlet.ShouldProcess($DisplayName, "Create single-tenant Entra App Registration ($redirectUri)")) {
            $existingApp = Invoke-AzJson -Arguments @(
                'ad', 'app', 'create',
                '--display-name', $DisplayName,
                '--sign-in-audience', 'AzureADMyOrg',
                '--web-redirect-uris', $redirectUri,
                '--web-home-page-url', $homePageUrl,
                '--enable-id-token-issuance', 'true',
                '--is-fallback-public-client', 'false',
                '--requested-access-token-version', '2'
            )
            Write-Host "Created single-tenant Entra App Registration '$DisplayName' (appId=$($existingApp.appId))." -ForegroundColor Green
        }
    }
    else {
        $appId = [string]$existingApp.appId
        $objectId = [string]$existingApp.id

        $webProp = Get-PropValue -Object $existingApp -Name 'web'
        $currentRedirects = @()
        $rawRedirects = Get-PropValue -Object $webProp -Name 'redirectUris'
        if ($null -ne $rawRedirects) {
            $currentRedirects = @($rawRedirects | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
        }
        $mergedRedirects = [System.Collections.Generic.List[string]]::new()
        foreach ($u in $currentRedirects) {
            if (-not $mergedRedirects.Contains($u)) { $mergedRedirects.Add($u) }
        }
        $redirectMissing = -not $mergedRedirects.Contains($redirectUri)
        if ($redirectMissing) {
            $mergedRedirects.Add($redirectUri)
        }

        $implicitGrant = Get-PropValue -Object $webProp -Name 'implicitGrantSettings'
        $idTokenEnabled = ((Get-PropValue -Object $implicitGrant -Name 'enableIdTokenIssuance') -eq $true)
        $currentHomePage = [string](Get-PropValue -Object $webProp -Name 'homePageUrl')
        $currentAudience = [string](Get-PropValue -Object $existingApp -Name 'signInAudience')
        $currentFallback = ((Get-PropValue -Object $existingApp -Name 'isFallbackPublicClient') -eq $true)
        $apiProp = Get-PropValue -Object $existingApp -Name 'api'
        $currentTokenVer = Get-PropValue -Object $apiProp -Name 'requestedAccessTokenVersion'

        $needsAppUpdate = $redirectMissing -or (-not $idTokenEnabled) -or ($currentHomePage -ne $homePageUrl) -or ($currentAudience -ne 'AzureADMyOrg') -or $currentFallback -or ($currentTokenVer -ne 2)
        if ($needsAppUpdate) {
            if ($IsDryRun) {
                Write-Host "[DryRun] Would update Entra App Registration '$DisplayName' ($appId) redirect URIs / ID token issuance / single-tenant settings." -ForegroundColor Yellow
            }
            elseif ($PSCmdlet.ShouldProcess($appId, 'Update Entra App Registration web redirect URIs and OIDC settings')) {
                $updateArgs = @(
                    'ad', 'app', 'update',
                    '--id', $appId,
                    '--sign-in-audience', 'AzureADMyOrg',
                    '--web-home-page-url', $homePageUrl,
                    '--enable-id-token-issuance', 'true',
                    '--is-fallback-public-client', 'false',
                    '--requested-access-token-version', '2',
                    '--web-redirect-uris'
                ) + @($mergedRedirects)
                & az @updateArgs --only-show-errors | Out-Null
                if ($LASTEXITCODE -ne 0) {
                    throw "Failed updating Entra App Registration '$appId' (exit $LASTEXITCODE)."
                }
                $existingApp = Invoke-AzJson -Arguments @('ad', 'app', 'show', '--id', $appId)
                Write-Host "Updated Entra App Registration '$DisplayName' (appId=$appId)." -ForegroundColor Green
            }
        }
        else {
            Write-Host "Entra App Registration '$DisplayName' (appId=$appId) already matches web redirect URI and OIDC settings." -ForegroundColor Cyan
        }
    }

    if ($null -ne $existingApp) {
        $appId = [string]$existingApp.appId
        $objectId = [string]$existingApp.id
        $identifierUri = "api://$appId"

        # 6. Ensure api://<appId> identifier URI is present for JWT audience compatibility
        $currentIdentifierUris = @()
        $rawIdentifierUris = Get-PropValue -Object $existingApp -Name 'identifierUris'
        if ($null -ne $rawIdentifierUris) {
            $currentIdentifierUris = @($rawIdentifierUris | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
        }
        if ($currentIdentifierUris -notcontains $identifierUri) {
            $mergedIdentifierUris = @($currentIdentifierUris + @($identifierUri)) | Select-Object -Unique
            if ($IsDryRun) {
                Write-Host "[DryRun] Would add identifier URI '$identifierUri' on app '$appId'." -ForegroundColor Yellow
            }
            elseif ($PSCmdlet.ShouldProcess($appId, "Set identifier URI $identifierUri")) {
                $idUriArgs = @('ad', 'app', 'update', '--id', $appId, '--identifier-uris') + $mergedIdentifierUris
                & az @idUriArgs --only-show-errors | Out-Null
                if ($LASTEXITCODE -ne 0) {
                    throw "Failed setting identifier URI '$identifierUri' on app '$appId' (exit $LASTEXITCODE)."
                }
                Write-Host "Configured identifier URI '$identifierUri'." -ForegroundColor Green
            }
        }

        # 7. Ensure delegated Microsoft Graph User.Read permission is registered
        $hasUserRead = $false
        $rawResourceAccess = Get-PropValue -Object $existingApp -Name 'requiredResourceAccess'
        foreach ($res in @($rawResourceAccess)) {
            if ((Get-PropValue -Object $res -Name 'resourceAppId') -eq $GraphResourceAppId) {
                foreach ($access in @(Get-PropValue -Object $res -Name 'resourceAccess')) {
                    if ((Get-PropValue -Object $access -Name 'id') -eq $GraphUserReadScopeId -and (Get-PropValue -Object $access -Name 'type') -eq 'Scope') {
                        $hasUserRead = $true
                        break
                    }
                }
            }
        }
        if (-not $hasUserRead) {
            if ($IsDryRun) {
                Write-Host "[DryRun] Would add Microsoft Graph delegated User.Read permission to app '$appId'." -ForegroundColor Yellow
            }
            elseif ($PSCmdlet.ShouldProcess($appId, 'Add Microsoft Graph delegated User.Read permission')) {
                & az ad app permission add --id $appId --api $GraphResourceAppId --api-permissions "$GraphUserReadScopeId=Scope" --only-show-errors | Out-Null
                if ($LASTEXITCODE -ne 0) {
                    throw "Failed adding Microsoft Graph User.Read permission to app '$appId' (exit $LASTEXITCODE)."
                }
                Write-Host 'Added Microsoft Graph delegated User.Read permission.' -ForegroundColor Green
            }
        }

        # 8. Ensure Service Principal exists (retry briefly for newly-created app replication)
        $spObj = Invoke-AzJson -Arguments @('ad', 'sp', 'show', '--id', $appId) -AllowNotFound
        if ($null -eq $spObj) {
            if ($IsDryRun) {
                Write-Host "[DryRun] Would create Service Principal for app '$appId'." -ForegroundColor Yellow
            }
            elseif ($PSCmdlet.ShouldProcess($appId, 'Create Service Principal')) {
                for ($attempt = 1; $attempt -le 4; $attempt++) {
                    $prevPref = $ErrorActionPreference
                    $ErrorActionPreference = 'Continue'
                    try {
                        $spRaw = & az ad sp create --id $appId --only-show-errors -o json 2>&1
                        $spExit = $LASTEXITCODE
                    }
                    finally {
                        $ErrorActionPreference = $prevPref
                    }
                    $spSplit = Split-NativeOutput -RawOutput $spRaw
                    if ($spExit -eq 0) {
                        $spObj = $spSplit.Stdout | ConvertFrom-Json
                        break
                    }
                    $errText = if ($spSplit.Stderr) { $spSplit.Stderr } else { $spSplit.Stdout }
                    if ($attempt -lt 4 -and $errText -match 'Request_ResourceNotFound|does not exist') {
                        Start-Sleep -Seconds 3
                        continue
                    }
                    throw "Failed creating Service Principal for app '$appId': $errText"
                }
                Write-Host "Created Service Principal (objectId=$($spObj.id))." -ForegroundColor Green
            }
        }
        if ($null -ne $spObj) {
            $spObjectId = [string]$spObj.id
        }
    }

    # 9. Determine whether a new client secret must be created or rotated
    $hasUnexpiredAppSecret = $false
    if (-not [string]::IsNullOrWhiteSpace($appId) -and -not $createdNewApp) {
        $creds = @(Invoke-AzJson -Arguments @('ad', 'app', 'credential', 'list', '--id', $appId))
        $nowUtc = [DateTimeOffset]::UtcNow
        foreach ($cred in $creds) {
            if ($cred.endDateTime) {
                $expiry = [DateTimeOffset]::Parse([string]$cred.endDateTime)
                if ($expiry -gt $nowUtc.AddDays(1)) {
                    $hasUnexpiredAppSecret = $true
                    break
                }
            }
        }
    }

    $hasConfiguredSecret = $hasExistingKvUri -or $hasExistingInlineSecret
    $needNewSecret = $RotateSecret.IsPresent -or $createdNewApp -or (-not $hasUnexpiredAppSecret) -or (-not $hasConfiguredSecret)

    $secretStorageMode = if ($IsDryRun) { 'dry-run' } else { 'reused-existing' }
    $kvSecretUri = if ($hasExistingKvUri) { $tfvarsKvUri } else { $null }
    $tfvarsUpdated = $false

    if ($needNewSecret) {
        if ($IsDryRun) {
            Write-Host "[DryRun] Would create/rotate client secret 'aca-easy-auth' (lifetime ${SecretLifetimeYears}y) and store it securely without printing." -ForegroundColor Yellow
        }
        elseif ($PSCmdlet.ShouldProcess($appId, "Create/rotate Entra client secret (lifetime ${SecretLifetimeYears}y)")) {
            $prevPref = $ErrorActionPreference
            $ErrorActionPreference = 'Continue'
            try {
                $credRaw = & az ad app credential reset `
                    --id $appId `
                    --append `
                    --display-name 'aca-easy-auth' `
                    --years $SecretLifetimeYears `
                    --only-show-errors `
                    -o json 2>&1
                $credExit = $LASTEXITCODE
            }
            finally {
                $ErrorActionPreference = $prevPref
            }
            $credSplit = Split-NativeOutput -RawOutput $credRaw
            $credRaw = $null
            if ($credExit -ne 0) {
                throw "Failed creating client secret for app '$appId' (exit $credExit)."
            }
            $credObj = $credSplit.Stdout | ConvertFrom-Json
            $credSplit = $null
            $newSecret = [string]$credObj.password
            $credObj = $null

            if ([string]::IsNullOrWhiteSpace($newSecret)) {
                throw 'Entra credential reset did not return a client secret.'
            }

            # Attempt Key Vault secret storage when configured and reachable (fast-fail on private/disabled KV)
            $storedInKv = $false
            if (-not $SkipKeyVault -and -not [string]::IsNullOrWhiteSpace($effectiveKeyVaultName)) {
                $kvHost = "$effectiveKeyVaultName.vault.azure.net"
                if (Test-TcpReachable -HostName $kvHost -Port 443 -TimeoutMs 4000) {
                    $prevPref = $ErrorActionPreference
                    $ErrorActionPreference = 'Continue'
                    try {
                        $kvOut = & az keyvault secret set `
                            --vault-name $effectiveKeyVaultName `
                            --name $KeyVaultSecretName `
                            --value $newSecret `
                            --query id `
                            -o tsv `
                            --only-show-errors 2>&1
                        $kvExit = $LASTEXITCODE
                    }
                    finally {
                        $ErrorActionPreference = $prevPref
                    }
                    $kvSplit = Split-NativeOutput -RawOutput $kvOut
                    $kvOut = $null
                    if ($kvExit -eq 0) {
                        $kvSecretUri = "https://$kvHost/secrets/$KeyVaultSecretName"
                        $secretStorageMode = 'key-vault'
                        $storedInKv = $true
                        Write-Host "Stored Entra client secret in Key Vault '$effectiveKeyVaultName' as '$KeyVaultSecretName' (versionless URI configured)." -ForegroundColor Green
                    }
                    else {
                        $kvErr = if ($kvSplit.Stderr) { $kvSplit.Stderr } else { $kvSplit.Stdout }
                        $kvSplit = $null
                        $firstErrLine = (($kvErr -split '\r?\n') | Where-Object { -not [string]::IsNullOrWhiteSpace($_) } | Select-Object -First 1)
                        Write-Warning (
                            "Key Vault '$effectiveKeyVaultName' data plane rejected secret write (expected when publicNetworkAccess=Disabled or private endpoint is unreachable from this workstation). " +
                            "Falling back to gitignored '$TfVarsFile'. To migrate to Key Vault later from a private VNet/VPN/GSA session, store the secret as '$KeyVaultSecretName' in '$effectiveKeyVaultName', " +
                            "set entra_auth_client_secret_kv_uri = `"https://$kvHost/secrets/$KeyVaultSecretName`", and set entra_auth_client_secret = null.`n" +
                            "Key Vault message: $firstErrLine"
                        )
                    }
                }
                else {
                    Write-Warning (
                        "Key Vault '$effectiveKeyVaultName' (${kvHost}:443) is not TCP-reachable within 4s from this workstation. " +
                        "Falling back to gitignored '$TfVarsFile'. When connected over private VNet/VPN/GSA, you can migrate the secret to Key Vault secret '$KeyVaultSecretName' and set entra_auth_client_secret_kv_uri."
                    )
                }
            }

            if (-not $storedInKv) {
                $kvSecretUri = $null
                $secretStorageMode = 'tfvars-gitignored'
            }
        }
    }
    else {
        Write-Host "Reusing existing Entra client secret configuration (storage=$($hasExistingKvUri ? 'key-vault' : 'tfvars-gitignored')). Pass -RotateSecret to force rotation." -ForegroundColor Cyan
    }

    # 10. Update gitignored infra/terraform.tfvars (non-destructive, preserving existing settings)
    if (-not $SkipTfVarsUpdate -and -not $IsDryRun -and -not [string]::IsNullOrWhiteSpace($appId)) {
        if ($PSCmdlet.ShouldProcess($TfVarsFile, 'Update Entra ID authentication variables in gitignored tfvars')) {
            $entries = [ordered]@{
                'require_entra_auth'   = 'true'
                'entra_auth_tenant_id' = (ConvertTo-HclQuotedString -Value $tenantId)
                'entra_auth_client_id' = (ConvertTo-HclQuotedString -Value $appId)
            }

            if ($secretStorageMode -eq 'key-vault' -and -not [string]::IsNullOrWhiteSpace($kvSecretUri)) {
                $entries['entra_auth_client_secret_kv_uri'] = (ConvertTo-HclQuotedString -Value $kvSecretUri)
                $entries['entra_auth_client_secret'] = 'null'
            }
            elseif ($secretStorageMode -eq 'tfvars-gitignored' -and -not [string]::IsNullOrWhiteSpace($newSecret)) {
                $entries['entra_auth_client_secret_kv_uri'] = 'null'
                $entries['entra_auth_client_secret'] = (ConvertTo-HclQuotedString -Value $newSecret)
            }

            Set-TfVarsEntries -Path $TfVarsFile -Entries $entries
            $entries = $null
            $tfvarsUpdated = $true
            Write-Host "Updated gitignored '$TfVarsFile' with Entra ID auth settings (secret value never printed)." -ForegroundColor Green
        }
    }
    elseif ($IsDryRun) {
        Write-Host "[DryRun] Would update gitignored '$TfVarsFile' with require_entra_auth, entra_auth_tenant_id, entra_auth_client_id, and secret reference." -ForegroundColor Yellow
    }

    # 11. Register the API token audience used by the web managed identity
    $apiAppId = Set-ApiAppRegistration -Name $ApiDisplayName -TenantId $tenantId -TfVarsLines $tfvarsLines

    # 12. Emit ONLY non-secret metadata
    [pscustomobject]@{
        DisplayName              = $DisplayName
        AppId                    = $appId
        ObjectId                 = $objectId
        ServicePrincipalObjectId = $spObjectId
        TenantId                 = $tenantId
        WebFqdn                  = $resolvedFqdn
        RedirectUri              = $redirectUri
        IdentifierUri            = $identifierUri
        ApiAppId                 = $apiAppId
        SecretStorageMode        = $secretStorageMode
        KeyVaultSecretUri        = $kvSecretUri
        TfVarsUpdated            = $tfvarsUpdated
        DryRun                   = $IsDryRun
    }
}
finally {
    $newSecret = $null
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
