#Requires -Version 7.2
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$scriptPath = Join-Path $PSScriptRoot '..\Start-OutsideInDeploy.ps1'
$tokens = $null
$parseErrors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile(
    $scriptPath, [ref]$tokens, [ref]$parseErrors
)
if ($parseErrors.Count) { throw ($parseErrors | Out-String) }
$helper = $ast.Find({
    param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $node.Name -eq 'Assert-DockerReady'
}, $true)
. ([scriptblock]::Create($helper.Extent.Text))

function Test-Case {
    param([string]$Name, [scriptblock]$Action)
    $script:Calls = [System.Collections.Generic.List[string]]::new()
    $script:Ready = $false
    $script:StartExit = 0
    $script:Engine = 'linux'
    $script:Context = 'desktop-linux'
    $script:StaysStopped = $false
    $script:Preview = $false
    & $Action
    Write-Host "PASS: $Name"
}

function Invoke-FakeDocker {
    $script:Calls.Add($args -join ' ')
    $global:LASTEXITCODE = 0
    switch ($args[0]) {
        'info' {
            if ($script:Ready) { $script:Engine }
            else { $global:LASTEXITCODE = 1 }
        }
        'context' { $script:Context }
        'desktop' {
            $global:LASTEXITCODE = $script:StartExit
            $script:Ready = -not $script:StaysStopped
        }
        default { throw "Unexpected Docker call: $args" }
    }
}

function Invoke-Check {
    Assert-DockerReady -DockerExe 'Invoke-FakeDocker' -TimeoutSeconds 30 -Preview:$script:Preview
}

function Assert-Throws {
    param([string]$Pattern)
    $caught = $null
    try { Invoke-Check } catch { $caught = $_.Exception.Message }
    if (-not $caught -or $caught -notlike $Pattern) {
        throw "Expected error '$Pattern', received '$caught'."
    }
}

$oldDockerHost = $env:DOCKER_HOST
try {
    Remove-Item Env:DOCKER_HOST -ErrorAction SilentlyContinue
    Test-Case 'Running engine is not restarted' {
        $script:Ready = $true
        Invoke-Check
        if ($script:Calls.Count -ne 1) { throw 'Running engine was modified.' }
    }
    Test-Case 'Stopped Desktop is started with a bounded wait and rechecked' {
        Invoke-Check
        if ($script:Calls.Count -ne 4 -or $script:Calls[2] -ne 'desktop start --timeout 30' -or
            $script:Calls[3] -notlike 'info *') { throw 'Missing startup or readiness check.' }
    }
    Test-Case 'Dry run does not start Docker' {
        $script:Preview = $true
        Invoke-Check
        if ($script:Calls.Count -ne 2) { throw 'Preview mutated Docker.' }
    }
    Test-Case 'Startup failure stops deployment' {
        $script:StartExit = 1
        Assert-Throws '*did not start within 30s*'
    }
    Test-Case 'Successful startup still requires a responsive engine' {
        $script:StaysStopped = $true
        Assert-Throws '*started but its engine is unavailable*'
    }
    Test-Case 'Windows containers are rejected' {
        $script:Ready = $true
        $script:Engine = 'windows'
        Assert-Throws '*requires Linux containers*'
    }
    Test-Case 'Remote contexts are not changed' {
        $script:Context = 'remote-build'
        Assert-Throws '*No build mode or Docker context was changed*'
        if ($script:Calls.Count -ne 2) { throw 'Remote engine was modified.' }
    }
    Test-Case 'DOCKER_HOST override is not replaced by Desktop' {
        $env:DOCKER_HOST = 'tcp://build-host:2376'
        Assert-Throws '*No build mode or Docker context was changed*'
        if ($script:Calls.Count -ne 2) { throw 'Explicit Docker host was modified.' }
    }
}
finally {
    if ($null -eq $oldDockerHost) { Remove-Item Env:DOCKER_HOST -ErrorAction SilentlyContinue }
    else { $env:DOCKER_HOST = $oldDockerHost }
}

$evidenceHelper = $ast.Find({
    param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $node.Name -eq 'Get-AzureDeploymentEvidence'
}, $true)
. ([scriptblock]::Create($evidenceHelper.Extent.Text))
$global:OutsideInTestBadImage = $false
function Invoke-FakeAzure {
    $global:LASTEXITCODE = 0
    $url = $args[($args.IndexOf('--url') + 1)]
    if ($url -like '*authConfigs*') { '{"enabled":true,"action":"RedirectToLoginPage","aad_enabled":true}'; return }
    if ($url -like '*jobs*') { '{"state":"Succeeded","image":"api@sha256:test","cron":"* * * * *"}'; return }
    $image = if ($url -like '*containerApps/api*') { 'api@sha256:test' } else { 'web@sha256:test' }
    if ($global:OutsideInTestBadImage) { $image = 'stale-image' }
    @{state='Succeeded'; latest_revision='r2'; ready_revision='r2'; image=$image} | ConvertTo-Json
}
$outputs = [pscustomobject]@{
    resource_group_name = @{value='test-group'}
    api_app_name = @{value='api'}
    web_app_name = @{value='web'}
    scheduled_job_names = @{value=[pscustomobject]@{news_scout='news-scout-job'}}
    scheduled_job_crons = @{value=[pscustomobject]@{news_scout='* * * * *'}}
}
try {
    $evidence = Get-AzureDeploymentEvidence -AzExe Invoke-FakeAzure -SubscriptionId test `
        -Outputs $outputs -ApiImage 'api@sha256:test' -WebImage 'web@sha256:test'
    if (-not $evidence.entra_auth_required -or $evidence.jobs.Count -ne 1 -or $evidence.apps.Count -ne 2) {
        throw 'Missing verified deployment evidence.'
    }
    Write-Host 'PASS: Release evidence checks ready revisions, immutable images, jobs, and Entra auth'
    $global:OutsideInTestBadImage = $true
    $caught = $null
    try {
        Get-AzureDeploymentEvidence -AzExe Invoke-FakeAzure -SubscriptionId test `
            -Outputs $outputs -ApiImage 'api@sha256:test' -WebImage 'web@sha256:test'
    }
    catch { $caught = $_.Exception.Message }
    if ($caught -notlike '*not ready on the expected immutable image*') { throw 'Stale image was accepted.' }
    Write-Host 'PASS: Release verification rejects source/production image drift'
}
finally {
    Remove-Variable OutsideInTestBadImage -Scope Global -ErrorAction SilentlyContinue
}
