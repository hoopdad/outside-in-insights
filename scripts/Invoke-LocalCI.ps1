#Requires -Version 7.2
<#
.SYNOPSIS
    Runs the full local CI/CD validation suite (no GitHub Actions required).
.DESCRIPTION
    Validates secret hygiene, package proxy configuration, Python lint/tests/CVE audit,
    Foundry Hosted Agent package integrity, TypeScript/Vitest/Vite/npm audit, and Terraform fmt/validate.
#>
[CmdletBinding()]
param(
    [switch]$SkipWeb,
    [switch]$SkipPython,
    [switch]$SkipTerraform,
    [switch]$SkipAudit,
    [string]$PythonExe = ''
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$results = [System.Collections.Generic.List[object]]::new()

function Invoke-Gate {
    param(
        [Parameter(Mandatory)][string]$Name,
        [Parameter(Mandatory)][scriptblock]$Action
    )
    Write-Host "`n=== GATE: $Name ===" -ForegroundColor Cyan
    $sw = [Diagnostics.Stopwatch]::StartNew()
    try {
        & $Action
        $sw.Stop()
        $results.Add([pscustomobject]@{ Gate = $Name; Status = 'PASS'; Seconds = [math]::Round($sw.Elapsed.TotalSeconds, 1) })
        Write-Host "PASS: $Name ($([math]::Round($sw.Elapsed.TotalSeconds, 1))s)" -ForegroundColor Green
    }
    catch {
        $sw.Stop()
        $results.Add([pscustomobject]@{ Gate = $Name; Status = 'FAIL'; Seconds = [math]::Round($sw.Elapsed.TotalSeconds, 1) })
        Write-Host "FAIL: $Name - $($_.Exception.Message)" -ForegroundColor Red
        throw
    }
}

Push-Location $RepoRoot
try {
    Invoke-Gate 'Secret & Public-Repo Hygiene' {
        & (Join-Path $PSScriptRoot 'Test-SecretHygiene.ps1') -RepoRoot $RepoRoot
        if ($LASTEXITCODE -ne 0) { throw "Test-SecretHygiene exited with $LASTEXITCODE" }
    }

    Invoke-Gate 'No GitHub Actions Workflows' {
        $wfDir = Join-Path $RepoRoot '.github\workflows'
        if (Test-Path -LiteralPath $wfDir) {
            $wf = @(Get-ChildItem -LiteralPath $wfDir -File -ErrorAction SilentlyContinue)
            if ($wf.Count -gt 0) { throw "Found unexpected GitHub Actions workflows in .github/workflows" }
        }
        Write-Host 'Verified: CI/CD runs locally (no .github/workflows).'
    }

    Invoke-Gate 'Secret Hygiene Scanner Tests' {
        & pwsh -NoProfile -File (Join-Path $PSScriptRoot 'tests\SecretHygiene.Tests.ps1')
        if ($LASTEXITCODE -ne 0) { throw "Secret hygiene scanner tests failed ($LASTEXITCODE)" }
    }

    Invoke-Gate 'Deployment Script Preflight Tests' {
        & pwsh -NoProfile -File (Join-Path $PSScriptRoot 'tests\Start-OutsideInDeploy.Tests.ps1')
        if ($LASTEXITCODE -ne 0) { throw "Deployment preflight tests failed ($LASTEXITCODE)" }
        & pwsh -NoProfile -File (Join-Path $PSScriptRoot 'tests\PrivateTransport.Tests.ps1')
        if ($LASTEXITCODE -ne 0) { throw "Private deployment transport tests failed ($LASTEXITCODE)" }
    }

    if (-not $SkipPython) {
        $py = $PythonExe
        if (-not $py) {
            $venvPy = Join-Path $RepoRoot '.venv\Scripts\python.exe'
            if (Test-Path -LiteralPath $venvPy) {
                $py = $venvPy
            }
            else {
                $py314 = & py -3.14 -c "import sys; print(sys.executable)" 2>$null
                if ($LASTEXITCODE -eq 0 -and $py314 -and (Test-Path -LiteralPath $py314.Trim())) {
                    $py = $py314.Trim()
                }
                else {
                    $py = (Get-Command python -ErrorAction Stop | Select-Object -First 1).Source
                }
            }
        }

        Invoke-Gate 'Python Ruff Lint & Format' {
            & $py -m ruff check agents api hosted scripts
            if ($LASTEXITCODE -ne 0) { throw "ruff check failed ($LASTEXITCODE)" }
            & $py -m ruff format --check agents api hosted scripts
            if ($LASTEXITCODE -ne 0) { throw "ruff format --check failed ($LASTEXITCODE)" }
        }

        Invoke-Gate 'Python Tests (agents + api)' {
            $env:OUTSIDE_IN_STORAGE_MODE = 'local'
            $env:OUTSIDE_IN_WORKFLOW_BACKEND = 'local'
            $agentsSrc = Join-Path $RepoRoot 'agents\src'
            $apiRoot = Join-Path $RepoRoot 'api'
            $env:PYTHONPATH = "$agentsSrc;$apiRoot"
            & $py -m pytest -c (Join-Path $RepoRoot 'agents\pyproject.toml') (Join-Path $RepoRoot 'agents\tests') -v
            if ($LASTEXITCODE -ne 0) { throw "agents pytest failed ($LASTEXITCODE)" }
            & $py -m pytest -c (Join-Path $RepoRoot 'api\pytest.ini') (Join-Path $RepoRoot 'api\tests') -v
            if ($LASTEXITCODE -ne 0) { throw "api pytest failed ($LASTEXITCODE)" }
        }

        Invoke-Gate 'Hosted Agent Package Integrity' {
            & $py hosted/build_hosted_packages.py --check
            if ($LASTEXITCODE -ne 0) { throw "build_hosted_packages --check failed ($LASTEXITCODE)" }
        }

        if (-not $SkipAudit) {
            Invoke-Gate 'Python Dependency & CVE Check' {
                & $py -m pip check
                if ($LASTEXITCODE -ne 0) { throw "pip check failed ($LASTEXITCODE)" }
                $hasAudit = & $py -c "import importlib.util; print(1 if importlib.util.find_spec('pip_audit') else 0)"
                if ($hasAudit.Trim() -eq '1') {
                    & $py -m pip_audit --progress-spinner off
                    if ($LASTEXITCODE -ne 0) { throw "pip-audit reported vulnerabilities ($LASTEXITCODE)" }
                }
                else {
                    Write-Warning 'pip-audit not installed in active venv; pip check passed.'
                }
            }
        }
    }

    if (-not $SkipWeb) {
        Push-Location (Join-Path $RepoRoot 'web')
        try {
            Invoke-Gate 'Web TypeScript Check' {
                npm run typecheck
                if ($LASTEXITCODE -ne 0) { throw "typecheck failed ($LASTEXITCODE)" }
            }

            Invoke-Gate 'Web Vitest Unit Tests' {
                npm test -- --run
                if ($LASTEXITCODE -ne 0) { throw "vitest failed ($LASTEXITCODE)" }
            }

            Invoke-Gate 'Web Production Build' {
                npm run build
                if ($LASTEXITCODE -ne 0) { throw "vite build failed ($LASTEXITCODE)" }
            }

            if (-not $SkipAudit) {
                Invoke-Gate 'Web Dependency CVE Audit' {
                    $auditOk = $false
                    for ($attempt = 1; $attempt -le 3; $attempt++) {
                        $out = npm audit --omit=dev --audit-level=high 2>&1 | Out-String
                        if ($LASTEXITCODE -eq 0) {
                            Write-Host $out.Trim()
                            $auditOk = $true
                            break
                        }
                        if ($out -match '429 Too Many Requests|RequestBlockedException') {
                            Write-Warning "npm audit hit proxy rate limit (attempt $attempt/3); waiting 8s..."
                            Start-Sleep -Seconds 8
                            continue
                        }
                        Write-Host $out
                        throw "npm audit found high/critical production vulnerabilities ($LASTEXITCODE)"
                    }
                    if (-not $auditOk) {
                        Write-Warning 'npm audit proxy rate-limited after 3 retries; rerun npm audit when proxy quota resets.'
                    }
                }
            }
        }
        finally {
            Pop-Location
        }
    }

    if (-not $SkipTerraform) {
        Push-Location (Join-Path $RepoRoot 'infra')
        try {
            Invoke-Gate 'Terraform Format & Validate' {
                terraform fmt -check -recursive
                if ($LASTEXITCODE -ne 0) { throw "terraform fmt -check failed ($LASTEXITCODE)" }
                terraform init -backend=false -input=false | Out-Null
                if ($LASTEXITCODE -ne 0) { throw "terraform init failed ($LASTEXITCODE)" }
                terraform validate
                if ($LASTEXITCODE -ne 0) { throw "terraform validate failed ($LASTEXITCODE)" }
            }
        }
        finally {
            Pop-Location
        }
    }

    Write-Host "`n=== LOCAL CI SUMMARY ===" -ForegroundColor Green
    $results | Format-Table -AutoSize
}
finally {
    Pop-Location
}
