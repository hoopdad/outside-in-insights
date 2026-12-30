#Requires -Version 7.2
<#
.SYNOPSIS
    Uses the existing lab-owned Bastion/SSH transport to publish local images or verify private HTTPS.
.DESCRIPTION
    Connection paths and ports come from gitignored JSON, never from tracked lab identifiers.
    Reuses the owning lab's strict SSH configuration and Windows Job-based process lifecycle.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$ConfigFile,
    [Parameter(Mandatory)][ValidateSet('Check', 'Publish', 'BuildAndPublish', 'Verify')][string]$Action,
    [ValidatePattern('^[a-z0-9]+\.azurecr\.io$')][string]$Registry,
    [ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9_.-]*$')][string]$ImageTag,
    [ValidatePattern('^[a-z0-9.-]+$')][string]$WebFqdn,
    [string]$PipIndexUrl = '',
    [string]$NpmRegistry = '',
    [string]$SourceCommit = ''
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$config = Get-Content -LiteralPath $ConfigFile -Raw | ConvertFrom-Json
$oldAzConfig = $env:AZURE_CONFIG_DIR
$oldDynamic = $env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL
$tunnel = $null
$archive = $null
$remoteCleanupNeeded = $false
$operationError = $null

function Assert-PrivateTransportClosed {
    param([Parameter(Mandatory)][int]$Port)
    $watch = [Diagnostics.Stopwatch]::StartNew()
    do {
        $remaining = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
        if (-not $remaining.Count) { return }
        Start-Sleep -Milliseconds 100
    } while ($watch.Elapsed.TotalSeconds -lt 5)
    throw "CLOSURE_UNKNOWN: port $Port remains listening after owned processes exited."
}

try {
    $env:AZURE_CONFIG_DIR = $config.AzureConfigDir
    $env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL = 'no'
    Import-Module (Join-Path $config.LabRepositoryRoot 'scripts\FoundryBrowser.psm1') -Force -DisableNameChecking
    Import-Module $config.ProcessOwnerModule -Force -DisableNameChecking
    $connection = Get-FoundryBrowserConfiguration -RepositoryRoot $config.LabRepositoryRoot `
        -ProfilePath (Join-Path $PSScriptRoot '..\.local-data\deploy-unused-profile') `
        -TunnelPort $config.TunnelPort -SocksPort $config.SocksPort
    $account = & az account show -o json | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $account.id -ne $connection.Subscription -or
        $account.tenantId -ne $connection.Tenant) {
        throw 'Private transport Azure profile does not match the lab registry subscription/tenant.'
    }
    $vm = & az vm get-instance-view --ids $connection.VmId --query 'instanceView.statuses[].code' -o tsv
    if ($LASTEXITCODE -ne 0) { throw 'Cannot read private command VM power state.' }
    if ($vm -notcontains 'PowerState/running') {
        if ($config.PSObject.Properties['StartCommandVm'] -and $config.StartCommandVm -and
            $vm -contains 'PowerState/deallocated') {
            Write-Host 'Starting the configured existing private deployment VM...'
            & az vm start --ids $connection.VmId --output none
            if ($LASTEXITCODE -ne 0) { throw 'Private command VM startup failed.' }
        }
        else { throw 'Private command VM is not running. Start it, or opt in with StartCommandVm in the private configuration.' }
    }

    $az = (Get-Command az -CommandType Application | Select-Object -First 1).Source
    $pwsh = (Get-Command pwsh -CommandType Application | Select-Object -First 1).Source
    $tunnelCommand = "& '$($az.Replace("'", "''"))' @(" +
        (($connection.TunnelArguments | ForEach-Object { "'$($_.Replace("'", "''"))'" }) -join ',') +
        '); exit $LASTEXITCODE'
    $tunnel = Start-LabChild -FilePath $pwsh -Arguments @(
        '-NoProfile', '-EncodedCommand',
        [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($tunnelCommand))
    )
    Wait-LabListener -Child $tunnel -Port $connection.TunnelPort -Seconds 90
    $sshArgs = @(Get-FoundrySshArguments $connection $config.IdentityFile $config.KnownHostsFile)

    if ($Action -eq 'Check') {
        if (-not $Registry) { throw 'Check requires -Registry.' }
        $probe = "set -eu; test `"`$(uname -m)`" = x86_64; docker info --format '{{.OSType}}'; code=`$(curl -sS -o /dev/null -w '%{http_code}' --connect-timeout 10 --max-time 20 https://$Registry/v2/); test `"`$code`" = 401; echo PRIVATE_REGISTRY_READY"
        $proxyChecks = @()
        if ($PipIndexUrl) { $proxyChecks += $PipIndexUrl.TrimEnd('/') + '/pip/' }
        if ($NpmRegistry) { $proxyChecks += $NpmRegistry.TrimEnd('/') + '/react' }
        foreach ($url in $proxyChecks) {
            if ($url) {
                $encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($url))
                $probe += "; curl -fsS -o /dev/null --connect-timeout 10 --max-time 30 `"`$(printf '%s' '$encoded' | base64 -d)`""
            }
        }
        & ssh @sshArgs $probe | Out-Host
        if ($LASTEXITCODE -ne 0) { throw 'Private build host/registry readiness failed.' }
        return
    }

    if ($Action -eq 'Verify') {
        if (-not $WebFqdn) { throw 'Verify requires -WebFqdn.' }
        $probe = "set -eu; for path in health api/status; do code=`$(curl -sS -o /dev/null -w '%{http_code}' --connect-timeout 10 --max-time 30 https://$WebFqdn/`$path); echo PROBE_`$path=`$code; case `$code in 200|302|401) ;; *) exit 1 ;; esac; done"
        $result = @(& ssh @sshArgs $probe)
        if ($LASTEXITCODE -ne 0) { throw "Private HTTPS verification failed: $($result -join '; ')" }
        return [pscustomobject]@{
            checked = $true
            mode = 'bastion-ssh'
            health = ($result | Where-Object { $_ -like 'PROBE_health=*' }) -replace '^PROBE_health=', ''
            status = ($result | Where-Object { $_ -like 'PROBE_api/status=*' }) -replace '^PROBE_api/status=', ''
        }
    }

    if (-not $Registry -or -not $ImageTag) { throw 'Publish requires -Registry and -ImageTag.' }
    $api = "$Registry/outside-in/api:$ImageTag"
    $web = "$Registry/outside-in/web:$ImageTag"
    $transferId = [guid]::NewGuid().ToString('N')
    $archive = Join-Path ([IO.Path]::GetTempPath()) "outside-in-$transferId.tar"
    $remoteArchive = "/home/azureuser/outside-in-$transferId.tar"
    if ($Action -eq 'BuildAndPublish') {
        if (-not $PipIndexUrl -or -not $NpmRegistry) { throw 'Native builds require both configured package proxies.' }
        if ($SourceCommit -notmatch '^[a-f0-9]{40}$') { throw 'Native builds require the verified full source commit.' }
        $repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
        & git -C $repoRoot archive $SourceCommit -o $archive
        if ($LASTEXITCODE -ne 0) { throw 'Committed source archive failed.' }
    }
    else {
        foreach ($image in @($api, $web)) {
            $inspectRaw = (& wslc image inspect -f json $image) | Out-String
            if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($inspectRaw)) {
                throw "Refusing to publish image not found in WSL Containers (wslc): $image"
            }
            $entry = @($inspectRaw | ConvertFrom-Json) | Select-Object -First 1
            $imgOs = if ($entry.PSObject.Properties['os']) { $entry.os } elseif ($entry.PSObject.Properties['platform']) { $entry.platform.os } else { '' }
            $imgArch = if ($entry.PSObject.Properties['architecture']) { $entry.architecture } elseif ($entry.PSObject.Properties['platform']) { $entry.platform.architecture } else { '' }
            $platform = "$imgOs/$imgArch".ToLowerInvariant()
            if ($platform -ne 'linux/amd64') {
                throw "Refusing to publish non-linux/amd64 image ($platform): $image. Build on an x86_64 host or use -ImageBuildMode PrivateVm."
            }
        }
        & wslc save -o $archive $api $web
        if ($LASTEXITCODE -ne 0) { throw 'wslc save failed.' }
    }
    $archiveHash = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
    $scpArgs = @($sshArgs[0..($sshArgs.Count - 2)])
    $scpArgs = @($scpArgs | Where-Object { $_ -ne '-T' })
    $scpArgs[$scpArgs.IndexOf('-p')] = '-P'
    Write-Host "Transferring SHA256-verified $Action archive to the existing private build host..."
    $remoteCleanupNeeded = $true
    & scp @scpArgs $archive "azureuser@127.0.0.1:$remoteArchive"
    if ($LASTEXITCODE -ne 0) { throw "Image transfer failed; possible partial archive: $remoteArchive" }

    $remote = @'
set -euo pipefail
archive='__ARCHIVE__'
export AZURE_CONFIG_DIR=$(mktemp -d)
export DOCKER_CONFIG=$(mktemp -d)
build_dir=''
cleanup() {
  rm -f "$archive"
  if [ -n "$build_dir" ]; then rm -rf "$build_dir"; fi
  rm -rf "$AZURE_CONFIG_DIR" "$DOCKER_CONFIG"
}
trap cleanup EXIT
echo '__HASH__  __ARCHIVE__' | sha256sum --check
__BUILD_OR_LOAD__
az login --identity --output none
ARM_TOKEN=$(az account get-access-token --resource https://management.azure.com/ --query accessToken -o tsv)
TENANT_ID=$(az account show --query tenantId -o tsv)
ACR_REFRESH=$(curl -sSf --max-time 60 -X POST 'https://__REGISTRY__/oauth2/exchange' \
  --data-urlencode 'grant_type=access_token' --data-urlencode 'service=__REGISTRY__' \
  --data-urlencode "tenant=$TENANT_ID" --data-urlencode "access_token=$ARM_TOKEN" |
  python3 -c 'import json,sys; print(json.load(sys.stdin)["refresh_token"])')
printf '%s' "$ACR_REFRESH" | docker login '__REGISTRY__' --username 00000000-0000-0000-0000-000000000000 --password-stdin
unset ARM_TOKEN ACR_REFRESH
docker push '__API__'
docker push '__WEB__'
echo "API_IMAGE=$(docker image inspect '__API__' --format '{{index .RepoDigests 0}}')"
echo "WEB_IMAGE=$(docker image inspect '__WEB__' --format '{{index .RepoDigests 0}}')"
'@
    $build = 'docker load -i "$archive"'
    if ($Action -eq 'BuildAndPublish') {
        $pipEncoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($PipIndexUrl))
        $npmEncoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($NpmRegistry))
        $build = @'
test "$(uname -m)" = x86_64
build_dir=$(mktemp -d /home/azureuser/outside-in-build-XXXXXXXX)
tar -xf "$archive" -C "$build_dir"
cd "$build_dir"
pip_index=$(printf '%s' '__PIP__' | base64 -d)
npm_registry=$(printf '%s' '__NPM__' | base64 -d)
docker build --platform linux/amd64 -f api/Dockerfile --build-arg "PIP_INDEX_URL=$pip_index" --build-arg 'APP_VERSION=__TAG__' -t '__API__' .
docker build --platform linux/amd64 -f web/Dockerfile --build-arg "NPM_REGISTRY=$npm_registry" --build-arg 'APP_VERSION=__TAG__' -t '__WEB__' web
'@
        $build = $build.Replace('__PIP__', $pipEncoded).Replace('__NPM__', $npmEncoded).Replace('__TAG__', $ImageTag)
    }
    $remote = $remote.Replace('__BUILD_OR_LOAD__', $build)
    $remote = $remote.Replace('__ARCHIVE__', $remoteArchive).Replace('__HASH__', $archiveHash).
        Replace('__REGISTRY__', $Registry).Replace('__API__', $api).Replace('__WEB__', $web).Replace("`r", '')
    $output = @(& ssh @sshArgs $remote)
    $publishExit = $LASTEXITCODE
    $remoteCleanupNeeded = $false
    $output | Where-Object { $_ -notmatch '^(API_IMAGE|WEB_IMAGE)=' } | Out-Host
    if ($publishExit -ne 0) { throw "Private registry publish failed ($publishExit)." }
    $apiPinned = @($output | Where-Object { $_ -match '^API_IMAGE=' }) -replace '^API_IMAGE=', ''
    $webPinned = @($output | Where-Object { $_ -match '^WEB_IMAGE=' }) -replace '^WEB_IMAGE=', ''
    if ($apiPinned.Count -ne 1 -or $webPinned.Count -ne 1 -or
        $apiPinned[0] -notmatch ('^' + [regex]::Escape("$Registry/outside-in/api@") + 'sha256:[a-f0-9]{64}$') -or
        $webPinned[0] -notmatch ('^' + [regex]::Escape("$Registry/outside-in/web@") + 'sha256:[a-f0-9]{64}$')) {
        throw 'Private publish did not return both immutable image digests.'
    }
    [pscustomobject]@{ api_image = $apiPinned[0]; web_image = $webPinned[0]; archive_sha256 = $archiveHash }
}
catch {
    $operationError = $_.Exception.Message
    throw
}
finally {
    try {
        if ($remoteCleanupNeeded) {
            & ssh @sshArgs "rm -f -- '$remoteArchive'" | Out-Host
            if ($LASTEXITCODE -ne 0) { Write-Warning "Remote archive cleanup unverified: $remoteArchive" }
        }
        if ($archive -and (Test-Path -LiteralPath $archive)) { Remove-Item -LiteralPath $archive }
    }
    finally {
        try {
            if ($tunnel) {
                Stop-LabChild -Child $tunnel
                try { Assert-PrivateTransportClosed -Port $connection.TunnelPort }
                catch {
                    if ($operationError) { throw "$operationError; $($_.Exception.Message)" }
                    throw
                }
                Write-Host 'Private deployment transport closed.'
            }
        }
        finally {
            $env:AZURE_CONFIG_DIR = $oldAzConfig
            $env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL = $oldDynamic
        }
    }
}
