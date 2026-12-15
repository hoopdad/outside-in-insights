#Requires -Version 7.2
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$helper = Join-Path $PSScriptRoot '..\Invoke-OutsideInPrivateTransport.ps1'
$fixture = Join-Path ([IO.Path]::GetTempPath()) ('outside-in-test-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path (Join-Path $fixture 'scripts') -Force | Out-Null
$global:OutsideInTestRemote = ''
$global:OutsideInTestTransferExit = 0
$global:OutsideInTestDigest = 'sha256:' + ('a' * 64)
$global:OutsideInTestClosingSnapshots = 0
$global:OutsideInTestWslcArch = 'amd64'
$global:OutsideInTestWslcCalls = [System.Collections.Generic.List[string]]::new()

function wslc {
    $global:OutsideInTestWslcCalls.Add($args -join ' ')
    $global:LASTEXITCODE = 0
    if ($args[0] -eq 'image' -and $args[1] -eq 'inspect') {
        "[{`"os`":`"linux`",`"architecture`":`"$global:OutsideInTestWslcArch`"}]"
        return
    }
    if ($args[0] -eq 'save') {
        $outIdx = $args.IndexOf('-o')
        Set-Content -LiteralPath $args[$outIdx + 1] -Value 'wslc image archive fixture'
        return
    }
    throw "Unexpected wslc call: $args"
}
function docker { throw "Local docker must never be called on Windows workstation: $args" }

function az {
    $global:LASTEXITCODE = 0
    if ($args[0] -eq 'account') { '{"id":"test-subscription","tenantId":"test-tenant"}' }
    elseif ($args[0] -eq 'vm') { 'PowerState/running' }
    else { throw "Unexpected az call: $args" }
}
function git {
    $global:LASTEXITCODE = 0
    if ($args -notcontains 'archive' -or $args -notcontains ('a' * 40)) { throw 'Expected exact committed archive.' }
    Set-Content -LiteralPath $args[-1] -Value 'committed source fixture'
}
function scp { $global:LASTEXITCODE = $global:OutsideInTestTransferExit }
function ssh {
    $global:LASTEXITCODE = 0
    if ($args[-1] -like 'rm -f -- *') { return }
    $global:OutsideInTestRemote = $args[-1]
    if ($global:OutsideInTestRemote -like '*PROBE_*') {
        'PROBE_health=302'
        'PROBE_api/status=302'
    }
    else {
        "API_IMAGE=testregistry.azurecr.io/outside-in/api@$global:OutsideInTestDigest"
        "WEB_IMAGE=testregistry.azurecr.io/outside-in/web@$global:OutsideInTestDigest"
    }
}
function Get-NetTCPConnection {
    if ($global:OutsideInTestClosingSnapshots -gt 0) {
        $global:OutsideInTestClosingSnapshots--
        [pscustomobject]@{LocalPort=12345}
    }
}

try {
    @'
function Get-FoundryBrowserConfiguration {
    [pscustomobject]@{
        Subscription='test-subscription'; Tenant='test-tenant'; VmId='test-vm'
        TunnelPort=12345; TunnelArguments=@('mock-tunnel')
    }
}
function Get-FoundrySshArguments {
    @('-T','-p','12345','-i','mock-key','azureuser@127.0.0.1')
}
'@ | Set-Content -LiteralPath (Join-Path $fixture 'scripts\FoundryBrowser.psm1')
    @'
function Start-LabChild { [pscustomobject]@{ Owned=$true } }
function Wait-LabListener {}
function Stop-LabChild { $global:OutsideInTestClosed=$true }
'@ | Set-Content -LiteralPath (Join-Path $fixture 'Owner.psm1')
    $config = Join-Path $fixture 'config.json'
    @{
        AzureConfigDir=$fixture; LabRepositoryRoot=$fixture
        ProcessOwnerModule=(Join-Path $fixture 'Owner.psm1')
        IdentityFile='mock-key'; KnownHostsFile='mock-known-hosts'; TunnelPort=12345; SocksPort=12346
    } | ConvertTo-Json | Set-Content -LiteralPath $config

    $global:OutsideInTestClosed = $false
    $result = & $helper -ConfigFile $config -Action BuildAndPublish -Registry testregistry.azurecr.io `
        -ImageTag main-test -PipIndexUrl 'https://proxy.invalid/pypi/simple/' -NpmRegistry 'https://proxy.invalid/npm/' -SourceCommit ('a' * 40)
    if ($result.api_image -ne "testregistry.azurecr.io/outside-in/api@$global:OutsideInTestDigest" -or
        $result.web_image -ne "testregistry.azurecr.io/outside-in/web@$global:OutsideInTestDigest" -or
        $result.archive_sha256 -notmatch '^[a-f0-9]{64}$') { throw 'Incorrect immutable publication receipt.' }
    if ($global:OutsideInTestRemote -notlike '*docker build --platform linux/amd64*' -or
        $global:OutsideInTestRemote -notlike '*sha256sum --check*' -or
        $global:OutsideInTestRemote -notlike '*az login --identity*' -or
        $global:OutsideInTestRemote -match '__[A-Z_]+__') { throw 'Incomplete native build command or source integrity check.' }
    if (-not $global:OutsideInTestClosed) { throw 'Transport was not closed.' }
    Write-Host 'PASS: Native build archives committed source, verifies transfer, pins both digests, and closes transport'

    $global:OutsideInTestClosingSnapshots = 1
    $verification = & $helper -ConfigFile $config -Action Verify -WebFqdn app.example.invalid
    if (-not $verification.checked -or $verification.health -ne '302' -or $verification.status -ne '302') {
        throw 'Incorrect private verification receipt.'
    }
    Write-Host 'PASS: Private endpoint verification parses actual SSH probe results'
    if ($global:OutsideInTestClosingSnapshots -ne 0) { throw 'Delayed listener closure was not checked.' }
    Write-Host 'PASS: Transport closure tolerates an initial stale listener snapshot after owned processes exit'

    $global:OutsideInTestTransferExit = 1
    $global:OutsideInTestClosed = $false
    $caught = $null
    try {
        & $helper -ConfigFile $config -Action BuildAndPublish -Registry testregistry.azurecr.io `
            -ImageTag main-test -PipIndexUrl 'https://proxy.invalid/pypi/simple/' -NpmRegistry 'https://proxy.invalid/npm/' -SourceCommit ('a' * 40)
    }
    catch { $caught = $_.Exception.Message }
    if ($caught -notlike '*Image transfer failed*' -or -not $global:OutsideInTestClosed) {
        throw 'Failed transfer did not fail closed and release the owned transport.'
    }
    Write-Host 'PASS: Transfer failure stops publication and closes transport'

    $global:OutsideInTestClosingSnapshots = 1000
    $caught = $null
    try {
        & $helper -ConfigFile $config -Action BuildAndPublish -Registry testregistry.azurecr.io `
            -ImageTag main-test -PipIndexUrl 'https://proxy.invalid/pypi/simple/' -NpmRegistry 'https://proxy.invalid/npm/' -SourceCommit ('a' * 40)
    }
    catch { $caught = $_.Exception.Message }
    if ($caught -notlike '*Image transfer failed*CLOSURE_UNKNOWN*') {
        throw 'Closure failure masked the original transfer failure.'
    }
    Write-Host 'PASS: Persistent closure failure retains both the operation error and CLOSURE_UNKNOWN'

    $global:OutsideInTestTransferExit = 0
    $global:OutsideInTestClosingSnapshots = 0
    $global:OutsideInTestWslcCalls.Clear()
    $global:OutsideInTestWslcArch = 'amd64'
    $publishResult = & $helper -ConfigFile $config -Action Publish -Registry testregistry.azurecr.io -ImageTag main-test
    if ($publishResult.api_image -ne "testregistry.azurecr.io/outside-in/api@$global:OutsideInTestDigest" -or
        $global:OutsideInTestWslcCalls.Count -ne 3 -or
        $global:OutsideInTestWslcCalls[2] -notlike 'save -o *') {
        throw 'Publish action did not inspect and save images via wslc.'
    }
    Write-Host 'PASS: Local image Publish action uses WSL Containers (wslc) without local docker'

    $global:OutsideInTestWslcArch = 'arm64'
    $caught = $null
    try {
        & $helper -ConfigFile $config -Action Publish -Registry testregistry.azurecr.io -ImageTag main-test
    }
    catch { $caught = $_.Exception.Message }
    if ($caught -notlike '*non-linux/amd64*linux/arm64*') {
        throw "Expected non-linux/amd64 rejection, got '$caught'."
    }
    Write-Host 'PASS: Local image Publish action rejects non-linux/amd64 wslc images'
}
finally {
    Remove-Module FoundryBrowser, Owner -ErrorAction SilentlyContinue
    Remove-Variable OutsideInTestClosed -Scope Global -ErrorAction SilentlyContinue
    Remove-Variable OutsideInTestRemote, OutsideInTestTransferExit, OutsideInTestDigest, OutsideInTestClosingSnapshots, OutsideInTestWslcArch, OutsideInTestWslcCalls -Scope Global -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $fixture -Recurse -Force
}
