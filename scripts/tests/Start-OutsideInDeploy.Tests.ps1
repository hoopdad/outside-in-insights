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
$global:OutsideInTestWaited = $false
$global:OutsideInTestWaitExit = 0
$global:OutsideInTestEnableTracing = $null
$global:OutsideInTestEnableInstrumentation = $null
$global:OutsideInTestLastApiQuery = ''
$global:OutsideInTestRemainingAcaJobs = @()
$global:OutsideInTestJobListExit = 0
function Invoke-FakeAzure {
    $global:LASTEXITCODE = 0
    if ($args[0] -eq 'resource') {
        if ($args[1] -ne 'wait' -or $args -notcontains '--timeout') { throw 'Expected bounded native readiness wait.' }
        $global:OutsideInTestWaited = $true
        $global:LASTEXITCODE = $global:OutsideInTestWaitExit
        return
    }
    if ($args[0] -eq 'containerapp' -and $args[1] -eq 'job' -and $args[2] -eq 'list') {
        $global:LASTEXITCODE = $global:OutsideInTestJobListExit
        if ($global:OutsideInTestJobListExit -ne 0) { return }
        if ($global:OutsideInTestRemainingAcaJobs.Count -eq 0) { '[]'; return }
        ConvertTo-Json -InputObject @($global:OutsideInTestRemainingAcaJobs) -Compress
        return
    }
    $url = $args[($args.IndexOf('--url') + 1)]
    $queryIdx = $args.IndexOf('--query')
    $query = if ($queryIdx -ge 0) { $args[($queryIdx + 1)] } else { '' }
    if ($url -like '*authConfigs*') { '{"enabled":true,"action":"RedirectToLoginPage","aad_enabled":true}'; return }
    $image = if ($url -like '*containerApps/api*') { 'api@sha256:test' } else { 'web@sha256:test' }
    if ($global:OutsideInTestBadImage) { $image = 'stale-image' }
    $ready = if ($global:OutsideInTestWaited) { 'r2' } else { 'r1' }
    $global:OutsideInTestWaited = $false
    $resp = @{state='Succeeded'; latest_revision='r2'; ready_revision=$ready; image=$image}
    if ($url -like '*containerApps/api*') {
        $global:OutsideInTestLastApiQuery = $query
        if ($null -ne $global:OutsideInTestEnableTracing) {
            $resp.enable_tracing = @($global:OutsideInTestEnableTracing)
        }
        if ($null -ne $global:OutsideInTestEnableInstrumentation) {
            $resp.enable_instrumentation = @($global:OutsideInTestEnableInstrumentation)
        }
    }
    $resp | ConvertTo-Json
}
$outputs = [pscustomobject]@{
    resource_group_name = @{value='test-group'}
    api_app_name = @{value='api'}
    web_app_name = @{value='web'}
}
$tracingOutputs = [pscustomobject]@{
    resource_group_name = @{value='test-group'}
    api_app_name = @{value='api'}
    web_app_name = @{value='web'}
    foundry_tracing_enabled = @{value=$true}
}
try {
    $evidence = Get-AzureDeploymentEvidence -AzExe Invoke-FakeAzure -SubscriptionId test `
        -Outputs $outputs -ApiImage 'api@sha256:test' -WebImage 'web@sha256:test'
    if (-not $evidence.entra_auth_required -or $evidence.retired_aca_jobs_remaining -ne 0 -or $evidence.apps.Count -ne 2 -or $evidence.Contains('jobs')) {
        throw 'Missing verified deployment evidence.'
    }
    Write-Host 'PASS: Release evidence waits for delayed readiness before checking images, retired ACA Jobs cleanup, and Entra auth'
    $global:OutsideInTestRemainingAcaJobs = @('outside-in-news-scout-job', 'outside-in-research-author-job')
    $caught = $null
    try {
        Get-AzureDeploymentEvidence -AzExe Invoke-FakeAzure -SubscriptionId test `
            -Outputs $outputs -ApiImage 'api@sha256:test' -WebImage 'web@sha256:test'
    }
    catch { $caught = $_.Exception.Message }
    if ($caught -notlike '*Retired ACA Jobs still exist*outside-in-news-scout-job*') {
        throw "Expected failure when retired ACA Jobs still exist, got '$caught'."
    }
    $global:OutsideInTestRemainingAcaJobs = @()
    $global:OutsideInTestJobListExit = 1
    $caught = $null
    try {
        Get-AzureDeploymentEvidence -AzExe Invoke-FakeAzure -SubscriptionId test `
            -Outputs $outputs -ApiImage 'api@sha256:test' -WebImage 'web@sha256:test'
    }
    catch { $caught = $_.Exception.Message }
    if ($caught -notlike '*Cannot verify retired ACA Jobs cleanup*') {
        throw "Expected failure when containerapp job list fails, got '$caught'."
    }
    $global:OutsideInTestJobListExit = 0
    Write-Host 'PASS: Release verification fails closed when stale ACA Jobs remain or job list fails'
    $global:OutsideInTestEnableTracing = 'true'
    $global:OutsideInTestEnableInstrumentation = 'true'
    $tracingEvidence = Get-AzureDeploymentEvidence -AzExe Invoke-FakeAzure -SubscriptionId test `
        -Outputs $tracingOutputs -ApiImage 'api@sha256:test' -WebImage 'web@sha256:test'
    if (-not $tracingEvidence.foundry_tracing_enabled -or
        $global:OutsideInTestLastApiQuery -notlike '*OUTSIDE_IN_ENABLE_TRACING*' -or
        $global:OutsideInTestLastApiQuery -notlike '*ENABLE_INSTRUMENTATION*') {
        throw 'Foundry tracing verification did not query or record tracing flags.'
    }
    Write-Host 'PASS: Release verification confirms OUTSIDE_IN_ENABLE_TRACING and ENABLE_INSTRUMENTATION when foundry_tracing_enabled is true'
    $global:OutsideInTestEnableTracing = 'false'
    $caught = $null
    try {
        Get-AzureDeploymentEvidence -AzExe Invoke-FakeAzure -SubscriptionId test `
            -Outputs $tracingOutputs -ApiImage 'api@sha256:test' -WebImage 'web@sha256:test'
    }
    catch { $caught = $_.Exception.Message }
    if ($caught -notlike '*Microsoft Foundry tracing enabled*') { throw 'Disabled OUTSIDE_IN_ENABLE_TRACING was accepted when foundry_tracing_enabled is true.' }
    $global:OutsideInTestEnableTracing = 'true'
    $global:OutsideInTestEnableInstrumentation = 'false'
    $caught = $null
    try {
        Get-AzureDeploymentEvidence -AzExe Invoke-FakeAzure -SubscriptionId test `
            -Outputs $tracingOutputs -ApiImage 'api@sha256:test' -WebImage 'web@sha256:test'
    }
    catch { $caught = $_.Exception.Message }
    if ($caught -notlike '*Microsoft Foundry tracing enabled*') { throw 'Disabled ENABLE_INSTRUMENTATION was accepted when foundry_tracing_enabled is true.' }
    Write-Host 'PASS: Release verification rejects missing or disabled tracing flags when foundry_tracing_enabled is true'
    $global:OutsideInTestEnableTracing = $null
    $global:OutsideInTestEnableInstrumentation = $null
    $global:OutsideInTestBadImage = $true
    $caught = $null
    try {
        Get-AzureDeploymentEvidence -AzExe Invoke-FakeAzure -SubscriptionId test `
            -Outputs $outputs -ApiImage 'api@sha256:test' -WebImage 'web@sha256:test'
    }
    catch { $caught = $_.Exception.Message }
    if ($caught -notlike '*not ready on the expected immutable image*') { throw 'Stale image was accepted.' }
    Write-Host 'PASS: Release verification rejects source/production image drift'
    $global:OutsideInTestBadImage = $false
    $global:OutsideInTestWaitExit = 1
    $caught = $null
    try {
        Get-AzureDeploymentEvidence -AzExe Invoke-FakeAzure -SubscriptionId test `
            -Outputs $outputs -ApiImage 'api@sha256:test' -WebImage 'web@sha256:test' -ReadinessTimeoutSeconds 10
    }
    catch { $caught = $_.Exception.Message }
    if ($caught -notlike '*did not become ready within 10s*') { throw 'Readiness timeout did not stop verification.' }
    Write-Host 'PASS: Readiness timeout fails closed without repeating deployment'

    $paramBlock = $ast.ParamBlock
    $hasSkipRoutines = @($paramBlock.Parameters | Where-Object { $_.Name.VariablePath.UserPath -eq 'SkipFoundryRoutines' }).Count -eq 1
    if (-not $hasSkipRoutines) { throw 'Start-OutsideInDeploy.ps1 is missing -SkipFoundryRoutines switch.' }
    Write-Host 'PASS: Start-OutsideInDeploy.ps1 exposes -SkipFoundryRoutines switch'

    foreach ($fnName in @('Get-TfVarString', 'Merge-PublicAzureNoProxy', 'Resolve-FoundryProjectEndpoint', 'Invoke-FoundryRoutinesProvisioner')) {
        $fnAst = $ast.Find({
            param($node)
            $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
            $node.Name -eq $fnName
        }, $true)
        if ($null -eq $fnAst) { throw "Missing helper function $fnName in Start-OutsideInDeploy.ps1." }
        . ([scriptblock]::Create($fnAst.Extent.Text))
    }

    $epFromOutputs = Resolve-FoundryProjectEndpoint `
        -TfLines @('foundry_account_name = "from-tfvars"', 'foundry_project_name = "proj-tfvars"') `
        -TerraformOutputs ([pscustomobject]@{ foundry_project_endpoint = @{ value = 'https://from-output.services.ai.azure.com/api/projects/proj-out/' } })
    if ($epFromOutputs -ne 'https://from-output.services.ai.azure.com/api/projects/proj-out') {
        throw "Expected Terraform output endpoint precedence, got '$epFromOutputs'."
    }
    $epFromTfVars = Resolve-FoundryProjectEndpoint `
        -TfLines @('foundry_account_name = "acct-example"', 'foundry_project_name = "outside-in-insights"')
    if ($epFromTfVars -ne 'https://acct-example.services.ai.azure.com/api/projects/outside-in-insights') {
        throw "Expected tfvars-derived endpoint, got '$epFromTfVars'."
    }
    Write-Host 'PASS: Resolve-FoundryProjectEndpoint resolves Terraform output and tfvars endpoints cleanly'

    $global:OutsideInTestRoutineCalls = [System.Collections.Generic.List[string]]::new()
    $global:OutsideInTestRoutineExit = 0
    $global:OutsideInTestRoutineVerified = $true
    function Invoke-FakePythonRoutines {
        $global:OutsideInTestRoutineCalls.Add($args -join ' ')
        $global:LASTEXITCODE = $global:OutsideInTestRoutineExit
        $modeIdx = $args.IndexOf('--mode')
        $mode = if ($modeIdx -ge 0) { $args[$modeIdx + 1] } else { '' }
        if ($mode -eq 'apply') {
            @{
                ok = ($global:OutsideInTestRoutineExit -eq 0)
                mode = 'apply'
                names = @('outside-in-news-scout-routine', 'outside-in-research-author-routine')
            } | ConvertTo-Json -Depth 4
            return
        }
        @{
            ok = $global:OutsideInTestRoutineVerified
            verified = $global:OutsideInTestRoutineVerified
            mode = 'verify'
            names = @('outside-in-news-scout-routine', 'outside-in-podcast-producer-routine')
            enabled = @{ 'outside-in-news-scout-routine' = $true; 'outside-in-podcast-producer-routine' = $true }
            crons = @{ 'outside-in-news-scout-routine' = '*/5 * * * *'; 'outside-in-podcast-producer-routine' = '0 8 * * 0' }
            agent_names = @{ 'outside-in-news-scout-routine' = 'outside-in-news-scout'; 'outside-in-podcast-producer-routine' = 'outside-in-podcast-producer' }
            action_types = @{ 'outside-in-news-scout-routine' = 'invoke_agent_responses_api'; 'outside-in-podcast-producer-routine' = 'invoke_agent_responses_api' }
            drifts = if ($global:OutsideInTestRoutineVerified) { @() } else { @('cron drift on news-scout') }
        } | ConvertTo-Json -Depth 6
    }

    $applied = Invoke-FoundryRoutinesProvisioner -PythonExe Invoke-FakePythonRoutines `
        -ScriptPath 'scripts\Provision-FoundryRoutines.py' `
        -ProjectEndpoint 'https://example.services.ai.azure.com/api/projects/outside-in-insights' `
        -Mode 'apply' `
        -SocksProxy 'socks5h://127.0.0.1:11082'
    if (-not $applied.ok -or $global:OutsideInTestRoutineCalls[0] -notlike '*--mode apply --json --socks-proxy socks5h://127.0.0.1:11082*') {
        throw 'Invoke-FoundryRoutinesProvisioner did not forward apply/json/socks-proxy flags.'
    }
    Write-Host 'PASS: Invoke-FoundryRoutinesProvisioner runs apply with --json and --socks-proxy'

    $global:OutsideInTestWaitExit = 0
    $hostedOutputs = [pscustomobject]@{
        resource_group_name = @{value='test-group'}
        api_app_name = @{value='api'}
        web_app_name = @{value='web'}
        foundry_project_endpoint = @{value='https://example.services.ai.azure.com/api/projects/outside-in-insights'}
    }
    $hostedEvidence = Get-AzureDeploymentEvidence -AzExe Invoke-FakeAzure -SubscriptionId test `
        -Outputs $hostedOutputs -ApiImage 'api@sha256:test' -WebImage 'web@sha256:test' `
        -WorkflowBackend 'hosted' -VerifyFoundryRoutines `
        -PythonExe Invoke-FakePythonRoutines `
        -FoundryRoutinesScript 'scripts\Provision-FoundryRoutines.py' `
        -SocksProxy 'socks5h://127.0.0.1:11082'
    if (-not $hostedEvidence.foundry_routines -or
        -not $hostedEvidence.foundry_routines.verified -or
        $hostedEvidence.foundry_routines.names.Count -ne 2 -or
        $hostedEvidence.retired_aca_jobs_remaining -ne 0) {
        throw 'Hosted evidence did not attach verified foundry_routines and zero remaining ACA Jobs.'
    }
    Write-Host 'PASS: Get-AzureDeploymentEvidence verifies Foundry Routines and zero remaining ACA Jobs'

    $global:OutsideInTestRoutineVerified = $false
    $caught = $null
    try {
        Get-AzureDeploymentEvidence -AzExe Invoke-FakeAzure -SubscriptionId test `
            -Outputs $hostedOutputs -ApiImage 'api@sha256:test' -WebImage 'web@sha256:test' `
            -WorkflowBackend 'hosted' -VerifyFoundryRoutines `
            -PythonExe Invoke-FakePythonRoutines `
            -FoundryRoutinesScript 'scripts\Provision-FoundryRoutines.py'
    }
    catch { $caught = $_.Exception.Message }
    if ($caught -notlike '*Foundry Routines verification failed*cron drift*') {
        throw "Expected Foundry Routines drift failure, got '$caught'."
    }
    Write-Host 'PASS: Get-AzureDeploymentEvidence fails closed on Foundry Routines drift'

    $global:OutsideInTestRoutineVerified = $true
    $localEvidence = Get-AzureDeploymentEvidence -AzExe Invoke-FakeAzure -SubscriptionId test `
        -Outputs $hostedOutputs -ApiImage 'api@sha256:test' -WebImage 'web@sha256:test' `
        -WorkflowBackend 'local' -VerifyFoundryRoutines `
        -PythonExe Invoke-FakePythonRoutines `
        -FoundryRoutinesScript 'scripts\Provision-FoundryRoutines.py'
    if ($localEvidence.Contains('foundry_routines')) {
        throw 'Local workflow_backend should not run Foundry Routines verification.'
    }
    Write-Host 'PASS: Local workflow_backend skips Foundry Routines verification'

    $mergedNoProxy = Merge-PublicAzureNoProxy -ExistingNoProxy 'corp.example.test,localhost'
    foreach ($expectedHost in @('corp.example.test', 'localhost', 'login.microsoftonline.com', 'management.azure.com', 'graph.microsoft.com')) {
        if (($mergedNoProxy -split ',') -notcontains $expectedHost) {
            throw "Expected Merge-PublicAzureNoProxy to contain '$expectedHost'; got '$mergedNoProxy'."
        }
    }
    if (@(($mergedNoProxy -split ',') | Where-Object { $_ -ieq 'localhost' }).Count -ne 1) {
        throw "Expected Merge-PublicAzureNoProxy to deduplicate 'localhost'; got '$mergedNoProxy'."
    }
    Write-Host 'PASS: Merge-PublicAzureNoProxy preserves custom entries and bypasses public Azure auth/ARM hosts'
}
finally {
    Remove-Variable OutsideInTestBadImage, OutsideInTestWaited, OutsideInTestWaitExit, OutsideInTestEnableTracing, OutsideInTestEnableInstrumentation, OutsideInTestLastApiQuery, OutsideInTestRemainingAcaJobs, OutsideInTestJobListExit, OutsideInTestRoutineCalls, OutsideInTestRoutineExit, OutsideInTestRoutineVerified -Scope Global -ErrorAction SilentlyContinue
}
