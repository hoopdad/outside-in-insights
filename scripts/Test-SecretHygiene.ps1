#Requires -Version 7.2
<#
.SYNOPSIS
    Scans repository tracked and untracked-nonignored files for environment-specific leaks or secrets.
.DESCRIPTION
    Ensures the repository remains safe for public GitHub publication by rejecting
    real Azure GUIDs, internal lab hostnames, private RFC1918 lab CIDRs, private keys,
    or proxy credentials in tracked or stageable files. Also rejects any tracked
    file under a private-drafts/ folder.
#>
[CmdletBinding()]
param(
    [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

Push-Location $RepoRoot
try {
    $files = @(
        git ls-files
        git ls-files --others --exclude-standard
    ) | Sort-Object -Unique | Where-Object {
        $_ -and (Test-Path -LiteralPath $_ -PathType Leaf) -and
        $_ -notmatch '\.(png|jpg|jpeg|gif|ico|webp|woff2?|ttf|eot|pdf|zip)$' -and
        $_ -ne 'scripts/Test-SecretHygiene.ps1'
    }

    $rules = [System.Collections.Generic.List[hashtable]]::new()
    @(
        @{ Name = 'PrivateKeyHeader'; Pattern = '-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----' }
        @{ Name = 'NpmAuthToken'; Pattern = '_authToken\s*=\s*(?!<|YOUR_|REDACTED|\$\{)[A-Za-z0-9._-]{10,}' }
        @{ Name = 'AzureStorageAccountKey'; Pattern = 'AccountKey=[A-Za-z0-9+/=]{20,}' }
        @{ Name = 'AzureSasToken'; Pattern = '[?&]sig=[A-Za-z0-9%+/=]{20,}' }
        @{ Name = 'PersonalWindowsUserPath'; Pattern = '[A-Za-z]:\\Users\\(?!<|your-|user|runner|ContainerAdministrator)[A-Za-z0-9._-]+\\' }
        @{ Name = 'InlineBearerToken'; Pattern = 'Bearer\s+eyJ[A-Za-z0-9_-]{20,}\.' }
        @{ Name = 'PrivateRfc1918Ip'; Pattern = '\b(?:10\.(?:[0-9]{1,2}|1[0-9]{2}|2[0-4][0-9]|25[0-5])\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3})\b' }
        @{ Name = 'SubscriptionPathWithRealGuid'; Pattern = '/subscriptions/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}' }
    ) | ForEach-Object { $rules.Add($_) }

    # Optional operator-local blocklist (gitignored as *.local.json) for environment-specific names/GUIDs
    $localBlocklist = Join-Path $RepoRoot '.secret-hygiene.local.json'
    if (Test-Path -LiteralPath $localBlocklist -PathType Leaf) {
        $extra = Get-Content -LiteralPath $localBlocklist -Raw | ConvertFrom-Json
        foreach ($entry in @($extra.patterns)) {
            if ($entry.name -and $entry.pattern) {
                $rules.Add(@{ Name = "Local:$($entry.name)"; Pattern = $entry.pattern })
            }
        }
    }

    $findings = [System.Collections.Generic.List[object]]::new()

    # .gitignore does not stop force-added files, so check the index by path for every file type.
    $privatePaths = @(git ls-files -- ':(icase,glob)**/private-drafts/**')
    if ($LASTEXITCODE -ne 0) { throw "git ls-files failed ($LASTEXITCODE)" }
    foreach ($rel in $privatePaths) {
        $findings.Add([pscustomobject]@{ File = $rel; Line = 0; Rule = 'PrivateDraftPath' })
    }

    foreach ($rel in $files) {
        $lines = @(Get-Content -LiteralPath $rel -ErrorAction SilentlyContinue)
        if ($lines.Count -eq 0) { continue }
        for ($i = 0; $i -lt $lines.Count; $i++) {
            $line = $lines[$i]
            # Allow well-known SSRF test IPs in tests only
            $isTestFile = $rel -match '(?:^|/)tests/' -or $rel -match '\.test\.(?:ts|tsx|js)$'
            foreach ($rule in $rules) {
                if ($isTestFile -and $rule.Name -eq 'PrivateRfc1918Ip') { continue }
                if ($line -match $rule.Pattern) {
                    $findings.Add([pscustomobject]@{
                        File = $rel
                        Line = $i + 1
                        Rule = $rule.Name
                    })
                }
            }
        }
    }

    if ($findings.Count -gt 0) {
        Write-Host 'FAIL: Secret / environment-specific hygiene violations detected:' -ForegroundColor Red
        $findings | Format-Table -AutoSize
        exit 1
    }

    Write-Host "PASS: Secret & public-repo hygiene scan passed across $($files.Count) files." -ForegroundColor Green
}
finally {
    Pop-Location
}
