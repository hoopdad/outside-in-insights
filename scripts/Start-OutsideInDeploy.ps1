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
      7. Optionally deploys Foundry Hosted Agents (`azd deploy` in `hosted/`) when `workflow_backend = "hosted"`.
      8. Runs Terraform plan/apply via `scripts/Deploy-OutsideInLab.ps1` (updating ACA apps and 1-minute ACA Jobs).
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
    [ValidateSet('LocalDocker', 'AcrBuild', 'Skip')][string]$ImageBuildMode = 'LocalDocker',
    [string]$PipIndexUrl = '',
    [string]$NpmRegistry = '',
    [string]$SocksProxy = '',
    [switch]$RunLocalCI,
    [switch]$SkipHostedAgents,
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

function Assert-ToolAvailable {
    param([Parameter(Mandatory)][string]$Name)
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $cmd) {
        throw "Required CLI tool not found on PATH: $Name"
    }
    return $cmd.Source
}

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
        if ($LASTEXITCODE -eq 0 -and $branch -eq 'main') {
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
    if ($ImageBuildMode -eq 'LocalDocker') { $null = Assert-ToolAvailable -Name 'docker' }

    $resolvedPipIndex = Resolve-PipIndexUrl -ExplicitUrl $PipIndexUrl -PythonExe $pythonExe
    $resolvedNpmRegistry = Resolve-NpmRegistry -ExplicitRegistry $NpmRegistry

    Write-Host "Python           : $pythonExe"
    Write-Host "workflow_backend : $workflowBackend"
    Write-Host "ImageBuildMode   : $ImageBuildMode"
    Write-Host "PyPI index       : $(Format-RedactedUrl $resolvedPipIndex)"
    Write-Host "npm registry     : $(Format-RedactedUrl $resolvedNpmRegistry)"

    if ($ImageBuildMode -ne 'Skip' -and [string]::IsNullOrWhiteSpace($resolvedPipIndex)) {
        throw 'No configured PyPI index found in PIP_INDEX_URL or pip config. Configure pip.ini or pass -PipIndexUrl (do not bypass package proxy).'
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
            if ($ImageBuildMode -eq 'LocalDocker') {
                $dockerExe = Assert-ToolAvailable -Name 'docker'
                Push-Location $RepoRoot
                try {
                    & $dockerExe build -f api/Dockerfile `
                        --build-arg "PIP_INDEX_URL=$resolvedPipIndex" `
                        --build-arg "APP_VERSION=$imageTag" `
                        -t $apiTagged .
                    if ($LASTEXITCODE -ne 0) { throw "docker build (api) failed ($LASTEXITCODE)" }

                    $webBuildArgs = @(
                        'build', '-f', (Join-Path $WebDir 'Dockerfile'),
                        '--build-arg', "APP_VERSION=$imageTag",
                        '-t', $webTagged
                    )
                    if (-not [string]::IsNullOrWhiteSpace($resolvedNpmRegistry)) {
                        $webBuildArgs += @('--build-arg', "NPM_REGISTRY=$resolvedNpmRegistry")
                    }
                    $webBuildArgs += $WebDir
                    & $dockerExe @webBuildArgs
                    if ($LASTEXITCODE -ne 0) { throw "docker build (web) failed ($LASTEXITCODE)" }

                    & $azExe acr login --name $acrName
                    if ($LASTEXITCODE -ne 0) { throw "az acr login failed ($LASTEXITCODE)" }

                    & $dockerExe push $apiTagged
                    if ($LASTEXITCODE -ne 0) { throw "docker push (api) failed ($LASTEXITCODE)" }

                    & $dockerExe push $webTagged
                    if ($LASTEXITCODE -ne 0) { throw "docker push (web) failed ($LASTEXITCODE)" }
                }
                finally {
                    Pop-Location
                }
            }
            elseif ($ImageBuildMode -eq 'AcrBuild') {
                Push-Location $RepoRoot
                try {
                    & $azExe acr build --registry $acrName --image "${apiRepo}:${imageTag}" `
                        --file api/Dockerfile `
                        --build-arg "PIP_INDEX_URL=$resolvedPipIndex" `
                        --build-arg "APP_VERSION=$imageTag" .
                    if ($LASTEXITCODE -ne 0) { throw "az acr build (api) failed ($LASTEXITCODE)" }

                    $acrWebArgs = @(
                        'acr', 'build', '--registry', $acrName,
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

            $apiDigest = (& $azExe acr repository show --name $acrName --image "${apiRepo}:${imageTag}" --query digest -o tsv).Trim()
            $webDigest = (& $azExe acr repository show --name $acrName --image "${webRepo}:${imageTag}" --query digest -o tsv).Trim()
            if (-not $apiDigest.StartsWith('sha256:') -or -not $webDigest.StartsWith('sha256:')) {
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

    # 6. Deploy Foundry Hosted Agents when workflow_backend = "hosted"
    $hostedDeployed = $false
    $hostedAzureYaml = Join-Path $HostedDir 'azure.yaml'
    if (-not $SkipHostedAgents -and $workflowBackend -eq 'hosted' -and (Test-Path -LiteralPath $hostedAzureYaml -PathType Leaf)) {
        Write-Step '6. Deploy Foundry Hosted Agents (azd deploy)'
        $azdExe = Assert-ToolAvailable -Name 'azd'
        if ($DryRun) {
            Write-Host "[DryRun] Would run '$azdExe deploy --no-prompt' in $HostedDir."
        }
        else {
            Push-Location $HostedDir
            try {
                & $azdExe deploy --no-prompt
                if ($LASTEXITCODE -ne 0) { throw "azd deploy failed ($LASTEXITCODE)" }
                $hostedDeployed = $true
            }
            finally {
                Pop-Location
            }
        }
    }
    else {
        Write-Step '6. Foundry Hosted Agents Deploy'
        Write-Host "Skipped (workflow_backend='$workflowBackend', SkipHostedAgents=$SkipHostedAgents)."
    }

    # 7. Apply Terraform (ACA apps + 1-minute scheduled ACA Jobs)
    $terraformApplied = $false
    $webFqdn = ''
    if (-not $SkipTerraform) {
        Write-Step '7. Terraform Plan & Apply (ACA Apps + 1-Minute ACA Jobs)'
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
                $webFqdn = (& terraform output -raw web_fqdn 2>$null)
                if ($null -ne $webFqdn) { $webFqdn = $webFqdn.Trim() }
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
    if (-not $DryRun -and -not [string]::IsNullOrWhiteSpace($webFqdn) -and -not [string]::IsNullOrWhiteSpace($SocksProxy)) {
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
        image_tag              = $imageTag
        api_image_digest       = if ($newApiImage -match '@(sha256:[a-f0-9]+)$') { $Matches[1] } else { '<unpinned>' }
        web_image_digest       = if ($newWebImage -match '@(sha256:[a-f0-9]+)$') { $Matches[1] } else { '<unpinned>' }
        workflow_backend       = $workflowBackend
        hosted_agents_deployed = $hostedDeployed
        hosted_manifest_sha256 = $hostedManifestHashes
        terraform_applied      = $terraformApplied
        verification           = $verification
    }

    if ($DryRun) {
        Write-Host '[DryRun] Preflight succeeded. Release record preview (nothing mutated):' -ForegroundColor Green
        $releaseRecord | ConvertTo-Json -Depth 5
    }
    else {
        New-Item -ItemType Directory -Path $ReleasesDir -Force | Out-Null
        $recordPath = Join-Path $ReleasesDir ("release-" + (Get-Date -Format 'yyyyMMdd-HHmmss') + "-$shortSha.json")
        $releaseRecord | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $recordPath -Encoding utf8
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
