#Requires -Version 7.2
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$scanner = Join-Path $PSScriptRoot '..\Test-SecretHygiene.ps1'
$fixture = Join-Path ([IO.Path]::GetTempPath()) ('outside-in-hygiene-' + [guid]::NewGuid().ToString('N'))

function Assert-Scan([string]$Case, [int]$ExpectedExit, [string]$ExpectedText) {
    $output = & pwsh -NoProfile -File $scanner -RepoRoot $fixture 2>&1 | Out-String
    if ($LASTEXITCODE -ne $ExpectedExit) { throw "$Case`: expected exit $ExpectedExit, got $LASTEXITCODE. $output" }
    if ($output -notmatch $ExpectedText) { throw "$Case`: output did not match '$ExpectedText'. $output" }
}

try {
    New-Item -ItemType Directory -Path $fixture | Out-Null
    git -C $fixture init --quiet
    Set-Content (Join-Path $fixture '.gitignore') 'private-drafts/'
    Set-Content (Join-Path $fixture 'README.md') 'Mentions private-drafts/ in text only.'
    New-Item -ItemType Directory -Path (Join-Path $fixture 'private-drafts') | Out-Null
    Set-Content (Join-Path $fixture 'private-drafts\note.md') 'draft'
    git -C $fixture add .
    Assert-Scan 'ignored draft' 0 'PASS'

    foreach ($path in 'private-drafts/note.md', 'docs/Private-Drafts/image.png') {
        $full = Join-Path $fixture $path
        New-Item -ItemType Directory -Path (Split-Path $full) -Force | Out-Null
        Set-Content $full 'draft'
        git -C $fixture add --force -- $path
        Assert-Scan "force-added $path" 1 'PrivateDraftPath'
        git -C $fixture rm --cached --quiet -- $path
    }
    Write-Host 'PASS: secret hygiene scanner tests.' -ForegroundColor Green
}
finally {
    Remove-Item -LiteralPath $fixture -Recurse -Force -ErrorAction SilentlyContinue
}
