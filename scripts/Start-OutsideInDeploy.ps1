#Requires -Version 7.2
<#
.SYNOPSIS
    End-to-end post-reboot deployment kickoff script for Outside-in Insights from reviewed `main`.
.DESCRIPTION
    Orchestrates a reproducible release from exact committed source on `main`:
      1. Verifies clean git working tree on `main` synced with `origin/main` (unless -AllowNonMain).
      2. Optionally runs local CI preflight (`scripts/Invoke-LocalCI.ps1`).
      3. Verifies Azure CLI authentication against the subscription in gitignored `infra/terraform.tfvars`.
      4. Resolves configured PyPI (`pip`) and npm (`~/.npmrc`) proxies without bypassing them or printing credentials.
      5. Re-stages Hosted Agent bundles (`hosted/build_hosted_packages.py`) with verified SHA256 manifests.
      6. Builds and pushes immutable `outside-in/api` and `outside-in/web` container images to ACR,
         resolves `@sha256:` digests, and updates `api_image` / `web_image` in gitignored `infra/terraform.tfvars`.
      7. Optionally deploys Foundry Hosted Agents (`azd deploy` in `hosted/`) and applies idempotent
         Microsoft Foundry Routines (`scripts/Provision-FoundryRoutines.py`) when `workflow_backend = "hosted"`.
      8. Runs Terraform plan/apply via `scripts/Deploy-OutsideInLab.ps1` (updating ACA apps)
         and verifies apps, zero remaining retired ACA Jobs, Entra auth, and Foundry Routines (`--mode verify --json`).
      9. Optionally verifies live `/health` and `/api/status` (direct or via `-SocksProxy` Bastion tunnel) and
         writes a durable non-secret release record under gitignored `.local-data/releases/`.

    Never commits or prints Azure secrets, tokens, or proxy credentials.
.EXAMPLE
    # Safe preflight preview after reboot (no mutations):
    pwsh -NoProfile -File .\scripts\Start-OutsideInDeploy.ps1 -DryRun

.EXAMPLE
    # Full interactive deployment from main (prompts before terraform apply):
    pwsh -NoProfile -File .\scripts\Start-OutsideInDeploy.ps1

.EXAMPLE
    # Full deployment with Bastion SOCKS5 live verification and explicit Azure CLI config dir:
    pwsh -NoProfile -File .\scripts\Start-OutsideInDeploy.ps1 -AzureConfigDir "$HOME\.azure-lab" -SocksProxy "socks5h://127.0.0.1:1080"
#>
[CmdletBinding()]
param(
    [string]$TfVarsFile = (Join-Path $PSScriptRoot '..\infra\terraform.tfvars'),
    [string]$AzureConfigDir = '',
    [string]$PrivateRegistryConfigFile = (Join-Path $PSScriptRoot '..\.local-data\deploy.private.json'),
    [ValidateSet('LocalWslc', 'PrivateVm', 'AcrBuild', 'Skip', 'LocalDocker')][string]$ImageBuildMode = 'LocalWslc',
    [ValidateRange(1, 1800)][int]$RevisionReadyTimeoutSeconds = 300,
    [string]$PipIndexUrl = '',
    [string]$NpmRegistry = '',
    [string]$SocksProxy = '',
    [switch]$RunLocalCI,
    [switch]$SkipHostedAgents,
    [switch]$SkipFoundryRoutines,
    [switch]$SkipTerraform,
    [switch]$AutoApprove,
    [switch]$AllowNonMain,
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$HostedDir = Join-Path $RepoRoot 'hosted'
$WebDir = Join-Path $RepoRoot 'web'
$ReleasesDir = Join-Path $RepoRoot '.local-data\releases'
$DeployLabScript = Join-Path $PSScriptRoot 'Deploy-OutsideInLab.ps1'
$LocalCIScript = Join-Path $PSScriptRoot 'Invoke-LocalCI.ps1'
$PrivateTransportScript = Join-Path $PSScriptRoot 'Invoke-OutsideInPrivateTransport.ps1'
$FoundryRoutinesScript = Join-Path $PSScriptRoot 'Provision-FoundryRoutines.py'
$usePrivateTransport = Test-Path -LiteralPath $PrivateRegistryConfigFile -PathType Leaf
if ($usePrivateTransport) {
    $privateConfig = Get-Content -LiteralPath $PrivateRegistryConfigFile -Raw | ConvertFrom-Json
    if (-not $AzureConfigDir) { $AzureConfigDir = $privateConfig.AzureConfigDir }
    if (-not $PSBoundParameters.ContainsKey('ImageBuildMode') -and $privateConfig.PSObject.Properties['ImageBuildMode']) {
        $ImageBuildMode = $privateConfig.ImageBuildMode
    }
}

function Write-Step {
    param([Parameter(Mandatory)][string]$Message)
    Write-Host "`n=== $Message ===" -ForegroundColor Cyan
}

function Format-RedactedUrl {
    param([string]$Url)
    if ([string]::IsNullOrWhiteSpace($Url)) { return '<unset>' }
    return ($Url -replace '://[^/@\s]+@', '://<redacted>@')
}

function Get-TfVarString {
    param(
        [Parameter(Mandatory)][AllowEmptyString()][AllowEmptyCollection()][string[]]$Lines,
        [Parameter(Mandatory)][string]$Key
    )
    $pattern = '^\s*' + [regex]::Escape($Key) + '\s*=\s*"((?:[^"\\]|\\.)*)"'
    foreach ($line in $Lines) {
        if ($line -match '^\s*#') { continue }
        if ($line -match $pattern) {
            return $Matches[1].Trim()
        }
    }
    return ''
}

function Get-TfVarBool {
    param(
        [Parameter(Mandatory)][AllowEmptyString()][AllowEmptyCollection()][string[]]$Lines,
        [Parameter(Mandatory)][string]$Key,
        [bool]$Default = $false
    )
    $pattern = '^\s*' + [regex]::Escape($Key) + '\s*=\s*(true|false)\b'
    foreach ($line in $Lines) {
        if ($line -match '^\s*#') { continue }
        if ($line -match $pattern) {
            return ($Matches[1].ToLowerInvariant() -eq 'true')
        }
    }
    return $Default
}

function Set-TfVarString {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][string]$Key,
        [Parameter(Mandatory)][string]$Value
    )
    $escaped = $Value.Replace('\', '\\').Replace('"', '\"')
    $lines = [System.Collections.Generic.List[string]]::new()
    $pattern = '^(\s*' + [regex]::Escape($Key) + '\s*=\s*).*$'
    $updated = $false
    foreach ($line in (Get-Content -LiteralPath $Path)) {
        if (-not $updated -and $line -notmatch '^\s*#' -and $line -match $pattern) {
            $lines.Add($Matches[1] + '"' + $escaped + '"')
            $updated = $true
        }
        else {
            $lines.Add($line)
        }
    }
    if (-not $updated) {
        $lines.Add("$Key = `"$escaped`"")
    }
    Set-Content -LiteralPath $Path -Value $lines -Encoding utf8
}

function Resolve-PythonExe {
    $candidates = @(
        (Join-Path $RepoRoot '.venv\Scripts\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Python\pythoncore-3.14-64\python.exe'),
        'python'
    )
    foreach ($candidate in $candidates) {
        if ($candidate -eq 'python') {
            $cmd = Get-Command python -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($cmd) { return $cmd.Source }
        }
        elseif (Test-Path -LiteralPath $candidate -PathType Leaf) {
            return $candidate
        }
    }
    throw 'Could not locate Python executable.'
}

function Resolve-PipIndexUrl {
    param([string]$ExplicitUrl, [Parameter(Mandatory)][string]$PythonExe)
    if (-not [string]::IsNullOrWhiteSpace($ExplicitUrl)) { return $ExplicitUrl.Trim() }
    if (-not [string]::IsNullOrWhiteSpace($env:PIP_INDEX_URL)) { return $env:PIP_INDEX_URL.Trim() }

    $configLines = @(& $PythonExe -m pip config list 2>$null)
    foreach ($line in $configLines) {
        if ($line -match "index-url\s*=\s*'([^']+)'") { return $Matches[1].Trim() }
        if ($line -match 'index-url\s*=\s*"([^"]+)"') { return $Matches[1].Trim() }
        if ($line -match 'index-url\s*=\s*(\S+)') { return $Matches[1].Trim() }
    }
    return ''
}

function Resolve-NpmRegistry {
    param([string]$ExplicitRegistry)
    if (-not [string]::IsNullOrWhiteSpace($ExplicitRegistry)) { return $ExplicitRegistry.Trim() }
    if (-not [string]::IsNullOrWhiteSpace($env:NPM_REGISTRY)) { return $env:NPM_REGISTRY.Trim() }

    $npmCmd = Get-Command npm -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $npmCmd) { return '' }
    $reg = (& $npmCmd.Source config get registry 2>$null | Select-Object -First 1)
    if ($null -eq $reg) { return '' }
    $trimmed = $reg.ToString().Trim()
    if ($trimmed -eq 'undefined' -or $trimmed -eq 'null') { return '' }
    return $trimmed
}

function Merge-PublicAzureNoProxy {
    param([string]$ExistingNoProxy = '')

    $required = @(
        'login.microsoftonline.com',
        'login.live.com',
        'login.windows.net',
        'management.azure.com',
        'graph.microsoft.com',
        'localhost',
        '127.0.0.1'
    )
    $entries = [System.Collections.Generic.List[string]]::new()
    $seen = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
    foreach ($part in ($ExistingNoProxy -split ',')) {
        $trimmed = $part.Trim()
        if (-not [string]::IsNullOrWhiteSpace($trimmed) -and $seen.Add($trimmed)) {
            $entries.Add($trimmed)
        }
    }
    foreach ($hostEntry in $required) {
        if ($seen.Add($hostEntry)) {
            $entries.Add($hostEntry)
        }
    }
    return ($entries -join ',')
}

function Assert-ToolAvailable {
    param([Parameter(Mandatory)][string]$Name)
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $cmd) {
        throw "Required CLI tool not found on PATH: $Name"
    }
    return $cmd.Source
}

function Get-HostArchitecture {
    $arch = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()
    if ($arch -ieq 'X64') { return 'amd64' }
    if ($arch -ieq 'Arm64') { return 'arm64' }
    return $arch.ToLowerInvariant()
}

function Assert-ImageBuildModeAllowed {
    param([Parameter(Mandatory)][string]$Mode)
    if ($Mode -eq 'LocalDocker') {
        throw "ImageBuildMode 'LocalDocker' (Docker Desktop) is prohibited. Never use or install Docker Desktop. Use -ImageBuildMode LocalWslc (WSL Containers on an x86_64 Windows host with WSL >= 2.9.3), -ImageBuildMode PrivateVm (native x86_64 Linux Command VM), or -ImageBuildMode AcrBuild (az acr build). Docs: https://learn.microsoft.com/en-us/windows/wsl/tutorials/wsl-containers#build-and-run-your-own-container-image"
    }
}

function Assert-WslcReady {
    param(
        [Parameter(Mandatory)][string]$WslcExe,
        [string]$HostArchitecture = (Get-HostArchitecture),
        [string]$TargetArchitecture = 'amd64',
        [switch]$Preview
    )
    $minWslVersion = [version]'2.9.3'
    $versionLines = @(& $WslcExe version 2>$null)
    if ($LASTEXITCODE -ne 0 -or $versionLines.Count -eq 0) {
        throw "WSL Containers ('wslc.exe') is unavailable. Never use or install Docker Desktop; update WSL to >= 2.9.3 ('wsl --update') and verify 'wslc version'. Docs: https://learn.microsoft.com/en-us/windows/wsl/tutorials/wsl-containers#build-and-run-your-own-container-image"
    }
    $versionText = ($versionLines -join "`n").Trim()
    $parsedVersion = $null
    if ($versionText -match '(\d+\.\d+\.\d+(?:\.\d+)?)') {
        $parsedVersion = [version]$Matches[1]
    }

    $infoLines = @(& $WslcExe info 2>$null)
    if ($LASTEXITCODE -ne 0 -or $infoLines.Count -eq 0) {
        throw "WSL Containers ('wslc info') failed. Verify WSL >= 2.9.3 ('wsl --version' and 'wslc info') without installing Docker Desktop."
    }
    $infoText = ($infoLines -join "`n").Trim()
    if ($infoText -match 'WSL version:\s*(\d+\.\d+\.\d+(?:\.\d+)?)') {
        $parsedVersion = [version]$Matches[1]
    }
    if ($null -eq $parsedVersion) {
        throw "Could not determine WSL version from 'wslc version' / 'wslc info' output ('$versionText'). Verify 'wsl --version' reports >= 2.9.3."
    }
    if ($parsedVersion -lt $minWslVersion) {
        throw "WSL version $parsedVersion is below the minimum required $minWslVersion for WSL Containers (wslc.exe). Run 'wsl --update' and verify 'wsl --version' and 'wslc version'."
    }

    $normalizedHost = $HostArchitecture.Trim().ToLowerInvariant()
    if ($normalizedHost -in @('x64', 'x86_64', 'amd64')) { $normalizedHost = 'amd64' }
    elseif ($normalizedHost -in @('arm64', 'aarch64')) { $normalizedHost = 'arm64' }

    $normalizedTarget = $TargetArchitecture.Trim().ToLowerInvariant()
    if ($normalizedTarget -in @('x64', 'x86_64', 'amd64')) { $normalizedTarget = 'amd64' }
    elseif ($normalizedTarget -in @('arm64', 'aarch64')) { $normalizedTarget = 'arm64' }

    if ($normalizedHost -ne $normalizedTarget) {
        throw "WSL Containers (wslc build) builds for the host WSL architecture (linux/$normalizedHost) and has no --platform cross-architecture flag for linux/$normalizedTarget. From an $normalizedHost Windows host, use -ImageBuildMode PrivateVm (native x86_64 Linux Command VM) or -ImageBuildMode AcrBuild (az acr build) for linux/$normalizedTarget Azure Container Apps images. Never install or use Docker Desktop."
    }

    if ($Preview) {
        Write-Host "[DryRun] WSL Containers ready (wslc / WSL $parsedVersion, host=linux/$normalizedHost, target=linux/$normalizedTarget)." -ForegroundColor Green
        return
    }
    Write-Host "WSL Containers ready (wslc / WSL $parsedVersion, build target: linux/$normalizedTarget)." -ForegroundColor Green
}

function Resolve-FoundryProjectEndpoint {
    param(
        [AllowEmptyString()][AllowEmptyCollection()][string[]]$TfLines = @(),
        [string]$HostedAzureYamlPath = '',
        [string]$HostedDir = '',
        $TerraformOutputs = $null
    )
    if ($null -ne $TerraformOutputs -and
        $TerraformOutputs.PSObject.Properties['foundry_project_endpoint'] -and
        $null -ne $TerraformOutputs.foundry_project_endpoint -and
        -not [string]::IsNullOrWhiteSpace($TerraformOutputs.foundry_project_endpoint.value)) {
        return $TerraformOutputs.foundry_project_endpoint.value.ToString().Trim().TrimEnd('/')
    }

    if ($TfLines.Count -gt 0) {
        $accountName = Get-TfVarString -Lines $TfLines -Key 'foundry_account_name'
        $projectName = Get-TfVarString -Lines $TfLines -Key 'foundry_project_name'
        if (-not [string]::IsNullOrWhiteSpace($accountName) -and $accountName -notmatch '^<.*>$' -and
            -not [string]::IsNullOrWhiteSpace($projectName) -and $projectName -notmatch '^<.*>$') {
            return "https://$accountName.services.ai.azure.com/api/projects/$projectName"
        }
    }

    if (-not [string]::IsNullOrWhiteSpace($HostedAzureYamlPath) -and
        (Test-Path -LiteralPath $HostedAzureYamlPath -PathType Leaf)) {
        foreach ($line in (Get-Content -LiteralPath $HostedAzureYamlPath)) {
            if ($line -match '^\s*endpoint:\s*(https://\S+/api/projects/\S+)\s*$') {
                return $Matches[1].Trim().TrimEnd('/')
            }
        }
    }

    if (-not [string]::IsNullOrWhiteSpace($HostedDir)) {
        $dotAzure = Join-Path $HostedDir '.azure'
        if (Test-Path -LiteralPath $dotAzure -PathType Container) {
            foreach ($envFile in (Get-ChildItem -LiteralPath $dotAzure -Filter '.env' -Recurse -File -ErrorAction SilentlyContinue)) {
                foreach ($line in (Get-Content -LiteralPath $envFile.FullName)) {
                    if ($line -match '^\s*(?:OUTSIDE_IN_)?FOUNDRY_PROJECT_ENDPOINT\s*=\s*"?(https://[^"\s]+/api/projects/[^"\s]+)"?\s*$') {
                        return $Matches[1].Trim().TrimEnd('/')
                    }
                }
            }
        }
    }

    return ''
}

function Invoke-FoundryRoutinesProvisioner {
    param(
        [Parameter(Mandatory)][string]$PythonExe,
        [Parameter(Mandatory)][string]$ScriptPath,
        [Parameter(Mandatory)][string]$ProjectEndpoint,
        [Parameter(Mandatory)][ValidateSet('apply', 'verify')][string]$Mode,
        [string]$SocksProxy = ''
    )
    if ([string]::IsNullOrWhiteSpace($ProjectEndpoint)) {
        throw "Cannot run Foundry Routines ($Mode): foundry_project_endpoint could not be resolved."
    }
    $cliArgs = @(
        $ScriptPath,
        '--project-endpoint', $ProjectEndpoint,
        '--mode', $Mode,
        '--json'
    )
    if (-not [string]::IsNullOrWhiteSpace($SocksProxy)) {
        $cliArgs += @('--socks-proxy', $SocksProxy)
    }
    $rawOutput = (& $PythonExe @cliArgs) | Out-String
    if ($LASTEXITCODE -ne 0) {
        throw "Provision-FoundryRoutines.py --mode $Mode failed (exit $LASTEXITCODE): $($rawOutput.Trim())"
    }
    $parsed = $rawOutput | ConvertFrom-Json
    if ($Mode -eq 'verify' -and -not $parsed.verified) {
        $driftText = if ($parsed.PSObject.Properties['drifts'] -and $parsed.drifts) {
            ($parsed.drifts -join '; ')
        }
        else { 'unknown drift' }
        throw "Foundry Routines verification failed: $driftText"
    }
    if (-not $parsed.ok) {
        throw "Foundry Routines ($Mode) reported failure: $($rawOutput.Trim())"
    }
    return $parsed
}

function Get-AzureDeploymentEvidence {
    param(
        [Parameter(Mandatory)][string]$AzExe,
        [Parameter(Mandatory)][string]$SubscriptionId,
        [Parameter(Mandatory)]$Outputs,
        [Parameter(Mandatory)][string]$ApiImage,
        [Parameter(Mandatory)][string]$WebImage,
        [ValidateRange(1, 1800)][int]$ReadinessTimeoutSeconds = 300,
        [string]$WorkflowBackend = 'local',
        [switch]$VerifyFoundryRoutines,
        [string]$PythonExe = '',
        [string]$FoundryRoutinesScript = '',
        [string]$FoundryProjectEndpoint = '',
        [string]$SocksProxy = ''
    )
    $resourceGroup = $Outputs.resource_group_name.value
    $base = "https://management.azure.com/subscriptions/$SubscriptionId/resourceGroups/$resourceGroup/providers/Microsoft.App"
    $tracingExpected = [bool]($Outputs.PSObject.Properties['foundry_tracing_enabled'] -and $null -ne $Outputs.foundry_tracing_enabled -and $Outputs.foundry_tracing_enabled.value -eq $true)
    $evidence = [ordered]@{ apps = [ordered]@{}; retired_aca_jobs_remaining = 0; entra_auth_required = $false; api_auth_web_identity_only = $false; foundry_tracing_enabled = $false }
    foreach ($kind in @('api', 'web')) {
        $name = $Outputs."${kind}_app_name".value
        $expectedImage = if ($kind -eq 'api') { $ApiImage } else { $WebImage }
        Write-Host "Waiting up to ${ReadinessTimeoutSeconds}s for the latest $kind revision to become ready..."
        $resourceId = "/subscriptions/$SubscriptionId/resourceGroups/$resourceGroup/providers/Microsoft.App/containerApps/$name"
        & $AzExe resource wait --ids $resourceId --api-version 2024-03-01 `
            --custom 'properties.latestReadyRevisionName==properties.latestRevisionName' `
            --interval 5 --timeout $ReadinessTimeoutSeconds --only-show-errors
        if ($LASTEXITCODE -ne 0) {
            throw "Latest $kind revision did not become ready within ${ReadinessTimeoutSeconds}s. No deployment was repeated."
        }
        $json = & $AzExe rest --method get --url "$base/containerApps/${name}?api-version=2024-03-01" `
            --query '{state:properties.provisioningState,latest_revision:properties.latestRevisionName,ready_revision:properties.latestReadyRevisionName,image:properties.template.containers[0].image,target_port:properties.configuration.ingress.targetPort,external_ingress:properties.configuration.ingress.external,workflow_backend:properties.template.containers[0].env[?name==`OUTSIDE_IN_WORKFLOW_BACKEND`].value,enable_tracing:properties.template.containers[0].env[?name==`OUTSIDE_IN_ENABLE_TRACING`].value,enable_instrumentation:properties.template.containers[0].env[?name==`ENABLE_INSTRUMENTATION`].value}' -o json
        if ($LASTEXITCODE -ne 0) { throw "Cannot verify deployed $kind app." }
        $app = $json | ConvertFrom-Json
        if ($app.state -ne 'Succeeded' -or -not $app.ready_revision -or
            $app.latest_revision -ne $app.ready_revision -or $app.image -ne $expectedImage) {
            throw "Deployed $kind app is not ready on the expected immutable image."
        }
        if ($kind -eq 'api') {
            $tracingVal = if ($app.PSObject.Properties['enable_tracing']) { @($app.enable_tracing) | Select-Object -First 1 } else { $null }
            $instrVal = if ($app.PSObject.Properties['enable_instrumentation']) { @($app.enable_instrumentation) | Select-Object -First 1 } else { $null }
            $apiTracingEnabled = ($tracingVal -ceq 'true' -and $instrVal -ceq 'true')
            if ($tracingExpected -and -not $apiTracingEnabled) {
                throw "Deployed api app does not have Microsoft Foundry tracing enabled (OUTSIDE_IN_ENABLE_TRACING='$tracingVal', ENABLE_INSTRUMENTATION='$instrVal')."
            }
            $evidence.foundry_tracing_enabled = $apiTracingEnabled
        }
        $evidence.apps[$kind] = $app
    }
    $remainingJobsJson = & $AzExe containerapp job list --subscription $SubscriptionId -g $resourceGroup `
        --query "[?starts_with(name, 'outside-in-')].name" -o json
    if ($LASTEXITCODE -ne 0) { throw 'Cannot verify retired ACA Jobs cleanup.' }
    $remainingJobsText = ($remainingJobsJson | Out-String).Trim()
    if ([string]::IsNullOrWhiteSpace($remainingJobsText)) {
        throw 'Cannot verify retired ACA Jobs cleanup: empty response.'
    }
    $remainingJobs = @($remainingJobsText | ConvertFrom-Json | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
    if ($remainingJobs.Count -gt 0) {
        throw "Retired ACA Jobs still exist in resource group '$resourceGroup': $($remainingJobs -join ', '). Remove them via Terraform before completing deployment."
    }
    $evidence.retired_aca_jobs_remaining = 0
    $webName = $Outputs.web_app_name.value
    $authJson = & $AzExe rest --method get --url "$base/containerApps/$webName/authConfigs/current?api-version=2024-03-01" `
        --query '{enabled:properties.platform.enabled,action:properties.globalValidation.unauthenticatedClientAction,aad_enabled:properties.identityProviders.azureActiveDirectory.enabled}' -o json
    if ($LASTEXITCODE -ne 0) { throw 'Cannot verify deployed Entra authentication.' }
    $auth = $authJson | ConvertFrom-Json
    if (-not $auth.enabled -or -not $auth.aad_enabled -or $auth.action -ne 'RedirectToLoginPage') {
        throw 'Deployed web app does not enforce Entra authentication.'
    }
    $evidence.entra_auth_required = $true

    $apiName = $Outputs.api_app_name.value
    $apiAuthJson = & $AzExe rest --method get --url "$base/containerApps/$apiName/authConfigs/current?api-version=2024-03-01" `
        --query '{enabled:properties.platform.enabled,action:properties.globalValidation.unauthenticatedClientAction,excluded_paths:properties.globalValidation.excludedPaths,aad_enabled:properties.identityProviders.azureActiveDirectory.enabled,applications:properties.identityProviders.azureActiveDirectory.validation.defaultAuthorizationPolicy.allowedApplications,identities:properties.identityProviders.azureActiveDirectory.validation.defaultAuthorizationPolicy.allowedPrincipals.identities}' -o json
    if ($LASTEXITCODE -ne 0) { throw 'Cannot verify deployed API authentication.' }
    $apiAuth = $apiAuthJson | ConvertFrom-Json
    if (-not $apiAuth.enabled -or -not $apiAuth.aad_enabled -or $apiAuth.action -ne 'Return401' -or @($apiAuth.excluded_paths | Where-Object { $_ }).Count -gt 0) {
        throw 'Deployed api app does not require authentication on every path.'
    }
    if ((@($apiAuth.applications) -join ',') -ne $Outputs.web_identity_client_id.value -or
        (@($apiAuth.identities) -join ',') -ne $Outputs.web_identity_principal_id.value) {
        throw 'Deployed api app does not restrict callers to the web managed identity.'
    }
    $evidence.api_auth_web_identity_only = $true

    if ($VerifyFoundryRoutines -and $WorkflowBackend -eq 'hosted') {
        $resolvedEndpoint = $FoundryProjectEndpoint
        if ([string]::IsNullOrWhiteSpace($resolvedEndpoint) -and
            $Outputs.PSObject.Properties['foundry_project_endpoint'] -and
            $null -ne $Outputs.foundry_project_endpoint -and
            -not [string]::IsNullOrWhiteSpace($Outputs.foundry_project_endpoint.value)) {
            $resolvedEndpoint = $Outputs.foundry_project_endpoint.value.ToString().Trim().TrimEnd('/')
        }
        if ([string]::IsNullOrWhiteSpace($resolvedEndpoint)) {
            throw 'Cannot verify Foundry Routines: foundry_project_endpoint could not be resolved.'
        }
        if ([string]::IsNullOrWhiteSpace($PythonExe) -or [string]::IsNullOrWhiteSpace($FoundryRoutinesScript)) {
            throw 'Cannot verify Foundry Routines: PythonExe and FoundryRoutinesScript are required.'
        }
        $routineArgs = @(
            $FoundryRoutinesScript,
            '--project-endpoint', $resolvedEndpoint,
            '--mode', 'verify',
            '--json'
        )
        if (-not [string]::IsNullOrWhiteSpace($SocksProxy)) {
            $routineArgs += @('--socks-proxy', $SocksProxy)
        }
        $routineRaw = (& $PythonExe @routineArgs) | Out-String
        if ($LASTEXITCODE -ne 0) {
            throw "Foundry Routines verification failed (exit $LASTEXITCODE): $($routineRaw.Trim())"
        }
        $routineVerified = $routineRaw | ConvertFrom-Json
        if (-not $routineVerified.verified) {
            $driftText = if ($routineVerified.PSObject.Properties['drifts'] -and $routineVerified.drifts) {
                ($routineVerified.drifts -join '; ')
            }
            else { 'unknown drift' }
            throw "Foundry Routines verification failed: $driftText"
        }
        $evidence.foundry_routines = [ordered]@{
            verified     = [bool]$routineVerified.verified
            names        = @($routineVerified.names)
            enabled      = $routineVerified.enabled
            crons        = $routineVerified.crons
            agent_names  = $routineVerified.agent_names
            action_types = $routineVerified.action_types
        }
    }

    return $evidence
}

Assert-ImageBuildModeAllowed -Mode $ImageBuildMode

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

    # 1. Source custody preflight
    Write-Step '1. Git Source Custody Preflight'
    Push-Location $RepoRoot
    try {
        $branch = (& git rev-parse --abbrev-ref HEAD).Trim()
        $headSha = (& git rev-parse HEAD).Trim()
        $shortSha = (& git rev-parse --short=8 HEAD).Trim()
        $dirty = @(& git status --porcelain)

        if ($dirty.Count -gt 0) {
            throw "Working tree has uncommitted changes ($($dirty.Count) entries). Commit or clean before deploying."
        }
        if (-not $AllowNonMain -and $branch -ne 'main') {
            throw "Refusing to deploy from branch '$branch'. Switch to reviewed 'main' or pass -AllowNonMain explicitly."
        }

        & git fetch origin main --quiet
        if ($LASTEXITCODE -ne 0) { throw 'Cannot verify source against origin/main: git fetch failed.' }
        if ($branch -eq 'main') {
            $originSha = (& git rev-parse origin/main).Trim()
            if ($headSha -ne $originSha) {
                throw "Local main ($headSha) differs from origin/main ($originSha). Pull/reconcile before deploying."
            }
        }
        Write-Host "Source verified: branch=$branch commit=$headSha (clean working tree)" -ForegroundColor Green
    }
    finally {
        Pop-Location
    }

    # 2. Optional local CI preflight
    if ($RunLocalCI) {
        Write-Step '2. Local CI Preflight'
        if ($DryRun) {
            Write-Host "[DryRun] Would execute: pwsh -NoProfile -File $LocalCIScript"
        }
        else {
            & pwsh -NoProfile -File $LocalCIScript
            if ($LASTEXITCODE -ne 0) { throw "Local CI failed ($LASTEXITCODE)" }
        }
    }

    # 3. Read environment targets from gitignored tfvars & check package proxies
    Write-Step '3. Configuration, Azure Auth & Package Proxy Preflight'
    $tfLines = @(Get-Content -LiteralPath $TfVarsFile)
    $subscriptionId = Get-TfVarString -Lines $tfLines -Key 'subscription_id'
    $acrName = Get-TfVarString -Lines $tfLines -Key 'acr_name'
    $workflowBackend = Get-TfVarString -Lines $tfLines -Key 'workflow_backend'
    if ([string]::IsNullOrWhiteSpace($workflowBackend)) { $workflowBackend = 'local' }
    $foundryTracingEnabled = Get-TfVarBool -Lines $tfLines -Key 'enable_foundry_tracing' -Default $true
    $currentApiImage = Get-TfVarString -Lines $tfLines -Key 'api_image'
    $currentWebImage = Get-TfVarString -Lines $tfLines -Key 'web_image'

    if ([string]::IsNullOrWhiteSpace($subscriptionId) -or $subscriptionId -match '^<.*>$') {
        throw "subscription_id is not populated in $TfVarsFile."
    }
    if ($ImageBuildMode -ne 'Skip' -and ([string]::IsNullOrWhiteSpace($acrName) -or $acrName -match '^<.*>$')) {
        throw "acr_name is not populated in $TfVarsFile."
    }

    $pythonExe = Resolve-PythonExe
    $azExe = Assert-ToolAvailable -Name 'az'
    $null = Assert-ToolAvailable -Name 'terraform'
    if ($ImageBuildMode -eq 'LocalWslc') { $null = Assert-ToolAvailable -Name 'wslc' }

    $resolvedPipIndex = Resolve-PipIndexUrl -ExplicitUrl $PipIndexUrl -PythonExe $pythonExe
    $resolvedNpmRegistry = Resolve-NpmRegistry -ExplicitRegistry $NpmRegistry

    Write-Host "Python           : $pythonExe"
    Write-Host "workflow_backend : $workflowBackend"
    Write-Host "foundry_tracing  : $foundryTracingEnabled"
    Write-Host "ImageBuildMode   : $ImageBuildMode"
    Write-Host "PyPI index       : $(Format-RedactedUrl $resolvedPipIndex)"
    Write-Host "npm registry     : $(Format-RedactedUrl $resolvedNpmRegistry)"

    if ($ImageBuildMode -ne 'Skip' -and [string]::IsNullOrWhiteSpace($resolvedPipIndex)) {
        throw 'No configured PyPI index found in PIP_INDEX_URL or pip config. Configure pip.ini or pass -PipIndexUrl (do not bypass package proxy).'
    }
    if ($ImageBuildMode -eq 'PrivateVm' -and -not $usePrivateTransport) {
        throw 'PrivateVm requires a populated -PrivateRegistryConfigFile (gitignored JSON).'
    }
    if ($ImageBuildMode -ne 'Skip' -and [string]::IsNullOrWhiteSpace($resolvedNpmRegistry)) {
        throw 'No configured npm registry found. Configure .npmrc or pass -NpmRegistry.'
    }

    $azAccountJson = & $azExe account show --output json 2>$null
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($azAccountJson)) {
        throw "Azure CLI is not authenticated. Run 'az login' (or configure your isolated lab profile and pass -AzureConfigDir) before deploying."
    }
    $azAccount = $azAccountJson | ConvertFrom-Json
    if ($azAccount.id -ne $subscriptionId) {
        Write-Host "Active Azure CLI subscription differs from tfvars; switching subscription context..." -ForegroundColor Yellow
        if (-not $DryRun) {
            & $azExe account set --subscription $subscriptionId
            if ($LASTEXITCODE -ne 0) { throw "Failed to select Azure subscription ($LASTEXITCODE)" }
        }
    }
    else {
        Write-Host 'Azure CLI subscription matches infra/terraform.tfvars.' -ForegroundColor Green
    }

    if ($ImageBuildMode -eq 'LocalWslc') {
        Assert-WslcReady -WslcExe (Assert-ToolAvailable -Name 'wslc') -Preview:$DryRun
    }
    if ($usePrivateTransport -and $ImageBuildMode -in @('LocalWslc', 'PrivateVm') -and -not $DryRun) {
        & $PrivateTransportScript -ConfigFile $PrivateRegistryConfigFile -Action Check `
            -Registry "$acrName.azurecr.io" -PipIndexUrl $resolvedPipIndex -NpmRegistry $resolvedNpmRegistry
    }

    # 4. Stage & verify Hosted Agent bundles
    Write-Step '4. Stage & Verify Foundry Hosted Agent Bundles'
    if ($DryRun) {
        Write-Host "[DryRun] Would run: $pythonExe hosted/build_hosted_packages.py"
    }
    else {
        Push-Location $RepoRoot
        try {
            & $pythonExe (Join-Path $HostedDir 'build_hosted_packages.py')
            if ($LASTEXITCODE -ne 0) { throw "build_hosted_packages.py failed ($LASTEXITCODE)" }
        }
        finally {
            Pop-Location
        }
    }

    # 5. Build & push container images and pin immutable @sha256 digests in gitignored tfvars
    $imageTag = "main-$shortSha"
    $newApiImage = $currentApiImage
    $newWebImage = $currentWebImage

    if ($ImageBuildMode -ne 'Skip') {
        Write-Step "5. Build & Push Immutable Container Images ($imageTag)"
        $apiRepo = 'outside-in/api'
        $webRepo = 'outside-in/web'
        $acrLoginServer = "$acrName.azurecr.io"
        $apiTagged = "${acrLoginServer}/${apiRepo}:${imageTag}"
        $webTagged = "${acrLoginServer}/${webRepo}:${imageTag}"

        if ($DryRun) {
            Write-Host "[DryRun] Mode=$ImageBuildMode -> would build & push $apiRepo`:$imageTag and $webRepo`:$imageTag to ACR, resolve @sha256 digests, and update api_image/web_image in $TfVarsFile."
        }
        else {
            if ($ImageBuildMode -eq 'LocalWslc') {
                $wslcExe = Assert-ToolAvailable -Name 'wslc'
                Push-Location $RepoRoot
                try {
                    & $wslcExe build -f api/Dockerfile `
                        --build-arg "PIP_INDEX_URL=$resolvedPipIndex" `
                        --build-arg "APP_VERSION=$imageTag" `
                        -t $apiTagged .
                    if ($LASTEXITCODE -ne 0) { throw "wslc build (api) failed ($LASTEXITCODE)" }

                    $webBuildArgs = @(
                        'build', '-f', (Join-Path $WebDir 'Dockerfile'),
                        '--build-arg', "APP_VERSION=$imageTag",
                        '-t', $webTagged
                    )
                    if (-not [string]::IsNullOrWhiteSpace($resolvedNpmRegistry)) {
                        $webBuildArgs += @('--build-arg', "NPM_REGISTRY=$resolvedNpmRegistry")
                    }
                    $webBuildArgs += $WebDir
                    & $wslcExe @webBuildArgs
                    if ($LASTEXITCODE -ne 0) { throw "wslc build (web) failed ($LASTEXITCODE)" }

                    if ($usePrivateTransport) {
                        $published = & $PrivateTransportScript -ConfigFile $PrivateRegistryConfigFile `
                            -Action Publish -Registry $acrLoginServer -ImageTag $imageTag
                    }
                    else {
                        $acrToken = (& $azExe acr login --name $acrName --expose-token --query accessToken -o tsv)
                        if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($acrToken)) {
                            throw "az acr login --expose-token failed ($LASTEXITCODE)"
                        }
                        $acrToken.Trim() | & $wslcExe login $acrLoginServer --username '00000000-0000-0000-0000-000000000000' --password-stdin
                        $loginExit = $LASTEXITCODE
                        $acrToken = $null
                        if ($loginExit -ne 0) { throw "wslc login ($acrLoginServer) failed ($loginExit)" }

                        & $wslcExe push $apiTagged
                        if ($LASTEXITCODE -ne 0) { throw "wslc push (api) failed ($LASTEXITCODE)" }

                        & $wslcExe push $webTagged
                        if ($LASTEXITCODE -ne 0) { throw "wslc push (web) failed ($LASTEXITCODE)" }
                    }
                }
                finally {
                    Pop-Location
                }
            }
            elseif ($ImageBuildMode -eq 'PrivateVm') {
                $published = & $PrivateTransportScript -ConfigFile $PrivateRegistryConfigFile `
                    -Action BuildAndPublish -Registry $acrLoginServer -ImageTag $imageTag `
                    -PipIndexUrl $resolvedPipIndex -NpmRegistry $resolvedNpmRegistry -SourceCommit $headSha
            }
            elseif ($ImageBuildMode -eq 'AcrBuild') {
                Push-Location $RepoRoot
                try {
                    & $azExe acr build --registry $acrName --image "${apiRepo}:${imageTag}" `
                        --platform linux/amd64 `
                        --file api/Dockerfile `
                        --build-arg "PIP_INDEX_URL=$resolvedPipIndex" `
                        --build-arg "APP_VERSION=$imageTag" .
                    if ($LASTEXITCODE -ne 0) { throw "az acr build (api) failed ($LASTEXITCODE)" }

                    $acrWebArgs = @(
                        'acr', 'build', '--platform', 'linux/amd64', '--registry', $acrName,
                        '--image', "${webRepo}:${imageTag}",
                        '--file', (Join-Path $WebDir 'Dockerfile'),
                        '--build-arg', "APP_VERSION=$imageTag"
                    )
                    if (-not [string]::IsNullOrWhiteSpace($resolvedNpmRegistry)) {
                        $acrWebArgs += @('--build-arg', "NPM_REGISTRY=$resolvedNpmRegistry")
                    }
                    $acrWebArgs += $WebDir
                    & $azExe @acrWebArgs
                    if ($LASTEXITCODE -ne 0) { throw "az acr build (web) failed ($LASTEXITCODE)" }
                }
                finally {
                    Pop-Location
                }
            }

            if ($ImageBuildMode -in @('LocalWslc', 'PrivateVm') -and $usePrivateTransport) {
                $apiDigest = ($published.api_image -split '@')[1]
                $webDigest = ($published.web_image -split '@')[1]
            }
            else {
                $apiDigest = & $azExe acr repository show --name $acrName --image "${apiRepo}:${imageTag}" --query digest -o tsv
                if ($LASTEXITCODE -ne 0) { throw 'Failed to resolve API image digest.' }
                $webDigest = & $azExe acr repository show --name $acrName --image "${webRepo}:${imageTag}" --query digest -o tsv
                if ($LASTEXITCODE -ne 0) { throw 'Failed to resolve web image digest.' }
            }
            if ($apiDigest -notmatch '^sha256:[a-f0-9]{64}$' -or $webDigest -notmatch '^sha256:[a-f0-9]{64}$') {
                throw "Failed to resolve immutable sha256 image digests from ACR (api='$apiDigest', web='$webDigest')."
            }

            $newApiImage = "${acrLoginServer}/${apiRepo}@${apiDigest}"
            $newWebImage = "${acrLoginServer}/${webRepo}@${webDigest}"

            New-Item -ItemType Directory -Path $ReleasesDir -Force | Out-Null
            $backupPath = Join-Path $ReleasesDir ("terraform.tfvars.bak-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
            Copy-Item -LiteralPath $TfVarsFile -Destination $backupPath -Force

            Set-TfVarString -Path $TfVarsFile -Key 'api_image' -Value $newApiImage
            Set-TfVarString -Path $TfVarsFile -Key 'web_image' -Value $newWebImage
            Write-Host "Pinned immutable digests in $TfVarsFile (backup: $backupPath):" -ForegroundColor Green
            Write-Host "  api_image -> $apiRepo@$apiDigest"
            Write-Host "  web_image -> $webRepo@$webDigest"
        }
    }
    else {
        Write-Step '5. Image Build Skipped (-ImageBuildMode Skip)'
        Write-Host 'Retaining existing pinned image digests in infra/terraform.tfvars.'
    }

    # 6. Deploy Foundry Hosted Agents & apply Foundry Routines when workflow_backend = "hosted"
    $hostedDeployed = $false
    $foundryRoutinesApplied = $false
    $hostedAzureYaml = Join-Path $HostedDir 'azure.yaml'
    if (-not $SkipHostedAgents -and $workflowBackend -eq 'hosted' -and (Test-Path -LiteralPath $hostedAzureYaml -PathType Leaf)) {
        Write-Step '6. Deploy Foundry Hosted Agents (azd deploy)'
        $azdExe = Assert-ToolAvailable -Name 'azd'
        if ($DryRun) {
            Write-Host "[DryRun] Would run '$azdExe deploy --no-prompt' in $HostedDir."
        }
        else {
            Push-Location $HostedDir
            $oldHttpsProxy = $env:HTTPS_PROXY
            $oldAllProxy = $env:ALL_PROXY
            $oldNoProxy = $env:NO_PROXY
            $oldNoProxyLower = $env:no_proxy
            try {
                if (-not [string]::IsNullOrWhiteSpace($SocksProxy)) {
                    $env:HTTPS_PROXY = $SocksProxy
                    $env:ALL_PROXY = $SocksProxy
                    $effectiveNoProxy = Merge-PublicAzureNoProxy -ExistingNoProxy $(
                        if (-not [string]::IsNullOrWhiteSpace($oldNoProxy)) { $oldNoProxy } else { $oldNoProxyLower }
                    )
                    $env:NO_PROXY = $effectiveNoProxy
                    $env:no_proxy = $effectiveNoProxy
                }
                & $azdExe deploy --no-prompt
                if ($LASTEXITCODE -ne 0) { throw "azd deploy failed ($LASTEXITCODE)" }
                $hostedDeployed = $true
            }
            finally {
                if ([string]::IsNullOrEmpty($oldHttpsProxy)) {
                    Remove-Item Env:HTTPS_PROXY -ErrorAction SilentlyContinue
                }
                else {
                    $env:HTTPS_PROXY = $oldHttpsProxy
                }
                if ([string]::IsNullOrEmpty($oldAllProxy)) {
                    Remove-Item Env:ALL_PROXY -ErrorAction SilentlyContinue
                }
                else {
                    $env:ALL_PROXY = $oldAllProxy
                }
                if ([string]::IsNullOrEmpty($oldNoProxy)) {
                    Remove-Item Env:NO_PROXY -ErrorAction SilentlyContinue
                }
                else {
                    $env:NO_PROXY = $oldNoProxy
                }
                if ([string]::IsNullOrEmpty($oldNoProxyLower)) {
                    Remove-Item Env:no_proxy -ErrorAction SilentlyContinue
                }
                else {
                    $env:no_proxy = $oldNoProxyLower
                }
                Pop-Location
            }
        }
    }
    else {
        Write-Step '6. Foundry Hosted Agents Deploy'
        Write-Host "Skipped (workflow_backend='$workflowBackend', SkipHostedAgents=$SkipHostedAgents)."
    }

    if ($workflowBackend -eq 'hosted' -and -not $SkipFoundryRoutines) {
        $foundryProjectEndpoint = Resolve-FoundryProjectEndpoint -TfLines $tfLines `
            -HostedAzureYamlPath $hostedAzureYaml -HostedDir $HostedDir
        if ([string]::IsNullOrWhiteSpace($foundryProjectEndpoint)) {
            throw 'Cannot provision Foundry Routines: could not resolve foundry_project_endpoint from tfvars, hosted/azure.yaml, or hosted/.azure/.env.'
        }
        if ($DryRun) {
            $proxyPreview = if (-not [string]::IsNullOrWhiteSpace($SocksProxy)) { " --socks-proxy $(Format-RedactedUrl $SocksProxy)" } else { '' }
            Write-Host "[DryRun] Would run: $pythonExe scripts/Provision-FoundryRoutines.py --project-endpoint $foundryProjectEndpoint --mode apply --json$proxyPreview"
        }
        else {
            Write-Host 'Applying Microsoft Foundry Routines (api-version=v1)...' -ForegroundColor Cyan
            $appliedRoutines = Invoke-FoundryRoutinesProvisioner -PythonExe $pythonExe `
                -ScriptPath $FoundryRoutinesScript `
                -ProjectEndpoint $foundryProjectEndpoint `
                -Mode 'apply' `
                -SocksProxy $SocksProxy
            $foundryRoutinesApplied = $true
            Write-Host "Applied $(@($appliedRoutines.names).Count) Foundry Routines: $(@($appliedRoutines.names) -join ', ')" -ForegroundColor Green
        }
    }
    else {
        Write-Host "Foundry Routines apply skipped (workflow_backend='$workflowBackend', SkipFoundryRoutines=$SkipFoundryRoutines)."
    }

    # 7. Apply Terraform (ACA apps; scheduling is managed by Foundry Routines)
    $terraformApplied = $false
    $webFqdn = ''
    $azureEvidence = $null
    if (-not $SkipTerraform) {
        Write-Step '7. Terraform Plan & Apply (ACA Apps)'
        $deployParams = @{
            Step       = if ($DryRun) { 'Plan' } else { 'Terraform' }
            TfVarsFile = $TfVarsFile
        }
        if ($AzureConfigDir) { $deployParams['AzureConfigDir'] = $AzureConfigDir }
        if ($AutoApprove -and -not $DryRun) { $deployParams['AutoApprove'] = $true }

        if ($DryRun) {
            Write-Host "[DryRun] Would invoke: $DeployLabScript -Step Plan -TfVarsFile $TfVarsFile"
        }
        else {
            & $DeployLabScript @deployParams
            if ($LASTEXITCODE -ne 0) { throw "Deploy-OutsideInLab.ps1 failed ($LASTEXITCODE)" }
            $terraformApplied = $true

            Push-Location (Join-Path $RepoRoot 'infra')
            try {
                $outputsJson = & terraform output -json
                if ($LASTEXITCODE -ne 0) { throw 'Cannot read applied Terraform outputs.' }
                $outputs = $outputsJson | ConvertFrom-Json
                $webFqdn = $outputs.web_fqdn.value
                if ($outputs.PSObject.Properties['foundry_tracing_enabled'] -and $null -ne $outputs.foundry_tracing_enabled) {
                    $foundryTracingEnabled = [bool]$outputs.foundry_tracing_enabled.value
                }
                $verifyFoundryRoutines = ($workflowBackend -eq 'hosted' -and -not $SkipFoundryRoutines)
                $verifiedEndpoint = Resolve-FoundryProjectEndpoint -TfLines $tfLines `
                    -HostedAzureYamlPath $hostedAzureYaml -HostedDir $HostedDir -TerraformOutputs $outputs
                $azureEvidence = Get-AzureDeploymentEvidence -AzExe $azExe -SubscriptionId $subscriptionId `
                    -Outputs $outputs -ApiImage $newApiImage -WebImage $newWebImage `
                    -ReadinessTimeoutSeconds $RevisionReadyTimeoutSeconds `
                    -WorkflowBackend $workflowBackend `
                    -VerifyFoundryRoutines:$verifyFoundryRoutines `
                    -PythonExe $pythonExe `
                    -FoundryRoutinesScript $FoundryRoutinesScript `
                    -FoundryProjectEndpoint $verifiedEndpoint `
                    -SocksProxy $SocksProxy
                $routineMsg = if ($verifyFoundryRoutines) { ', and Foundry Routines' } else { '' }
                Write-Host "Verified ready app revisions, exact image digests, zero remaining ACA Jobs, Entra authentication$routineMsg." -ForegroundColor Green
            }
            finally {
                Pop-Location
            }
        }
    }
    else {
        Write-Step '7. Terraform Apply Skipped (-SkipTerraform)'
    }

    # 8. Optional Live Probe (via Bastion SOCKS5 proxy or direct VNet)
    $verification = [ordered]@{
        checked = $false
        mode    = if ($SocksProxy) { 'socks5-proxy' } else { 'not-run' }
        health  = $null
        status  = $null
    }
    if (-not $DryRun -and $webFqdn -and $usePrivateTransport) {
        Write-Step '8. Live Endpoint Verification (via Existing Bastion/SSH)'
        $verification = & $PrivateTransportScript -ConfigFile $PrivateRegistryConfigFile -Action Verify -WebFqdn $webFqdn
        Write-Host "  GET /health     -> HTTP $($verification.health)"
        Write-Host "  GET /api/status -> HTTP $($verification.status)"
    }
    elseif (-not $DryRun -and -not [string]::IsNullOrWhiteSpace($webFqdn) -and -not [string]::IsNullOrWhiteSpace($SocksProxy)) {
        Write-Step '8. Live Endpoint Verification (via SOCKS5 Proxy)'
        $curlExe = Assert-ToolAvailable -Name 'curl.exe'
        $healthCode = (& $curlExe -sS -o NUL -w '%{http_code}' --proxy $SocksProxy --max-time 15 "https://$webFqdn/health").Trim()
        $statusCode = (& $curlExe -sS -o NUL -w '%{http_code}' --proxy $SocksProxy --max-time 15 "https://$webFqdn/api/status").Trim()
        $verification.checked = $true
        $verification.health = $healthCode
        $verification.status = $statusCode
        Write-Host "  GET /health     -> HTTP $healthCode"
        Write-Host "  GET /api/status -> HTTP $statusCode (302/401 expected without browser Entra session)"
    }

    # 9. Write durable non-secret release record under gitignored .local-data/releases/
    Write-Step '9. Release Record'
    $hostedManifestHashes = [ordered]@{}
    $distDir = Join-Path $HostedDir 'dist'
    if (Test-Path -LiteralPath $distDir -PathType Container) {
        Get-ChildItem -LiteralPath $distDir -Filter 'manifest.json' -Recurse -File | Sort-Object FullName | ForEach-Object {
            $agentFolder = Split-Path -Leaf (Split-Path -Parent $_.FullName)
            $hash = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
            $hostedManifestHashes[$agentFolder] = $hash
        }
    }

    $releaseRecord = [ordered]@{
        timestamp_utc          = (Get-Date).ToUniversalTime().ToString('o')
        dry_run                = [bool]$DryRun
        git_branch             = $branch
        git_commit             = $headSha
        image_build_mode       = $ImageBuildMode
        image_platform         = 'linux/amd64'
        private_registry_transport = [bool]$usePrivateTransport
        image_tag              = $imageTag
        api_image_digest       = if ($newApiImage -match '@(sha256:[a-f0-9]+)$') { $Matches[1] } else { '<unpinned>' }
        web_image_digest       = if ($newWebImage -match '@(sha256:[a-f0-9]+)$') { $Matches[1] } else { '<unpinned>' }
        workflow_backend         = $workflowBackend
        foundry_tracing_enabled  = $foundryTracingEnabled
        hosted_agents_deployed   = $hostedDeployed
        foundry_routines_applied = $foundryRoutinesApplied
        hosted_manifest_sha256   = $hostedManifestHashes
        terraform_applied      = $terraformApplied
        configuration_sha256   = (Get-FileHash -LiteralPath $TfVarsFile -Algorithm SHA256).Hash.ToLowerInvariant()
        azure_deployment       = $azureEvidence
        verification           = $verification
    }

    if ($DryRun) {
        Write-Host '[DryRun] Preflight succeeded. Release record preview (nothing mutated):' -ForegroundColor Green
        $releaseRecord | ConvertTo-Json -Depth 8
    }
    else {
        New-Item -ItemType Directory -Path $ReleasesDir -Force | Out-Null
        $recordPath = Join-Path $ReleasesDir ("release-" + (Get-Date -Format 'yyyyMMdd-HHmmss') + "-$shortSha.json")
        $releaseRecord | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $recordPath -Encoding utf8
        Write-Host "Release record saved (gitignored): $recordPath" -ForegroundColor Green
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
