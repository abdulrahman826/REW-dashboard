# Build the frontend in a temp folder (no node_modules inside OneDrive) and copy dist to <home>\app\frontend\dist.
param([string]$HomeDir, [string]$BuildDir = (Join-Path $env:TEMP 'rinaaz-build'))
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
$L = Get-RinaazLayout (Get-RinaazHome $HomeDir)
try {
    $nv = $null
    if (Get-Command node -ErrorAction SilentlyContinue) { $nv = (& node --version) }
    if (-not $nv -or [int](($nv -replace '^v', '') -split '\.')[0] -lt 20) {
        Write-Step FAIL 'Node.js 20 or newer is required to build the web pages. Install the LTS version from https://nodejs.org/ and run this again.'
        exit 1
    }
    Write-Step ok "Node $nv found"
    $src = Join-Path $L.Repo 'frontend'
    if (Test-Path -LiteralPath $BuildDir) { Remove-Item -LiteralPath $BuildDir -Recurse -Force }
    & robocopy.exe $src $BuildDir /E /XD node_modules dist coverage test-results playwright-report /XF '*.tsbuildinfo' /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed ($LASTEXITCODE)" }
    Write-Step ok "frontend copied to $BuildDir"
    Push-Location $BuildDir
    try {
        if ((Invoke-Native 'npm.cmd' @('ci', '--no-audit', '--no-fund')) -ne 0) { Write-Step FAIL 'npm ci failed (is the internet connection working?). See the messages above.'; exit 1 }
        Write-Step ok 'npm ci'
        if ((Invoke-Native 'npm.cmd' @('run', 'build')) -ne 0) { Write-Step FAIL 'the frontend build failed; see the messages above.'; exit 1 }
        Write-Step ok 'npm run build'
    } finally { Pop-Location }
    New-Item -ItemType Directory -Force -Path $L.Dist | Out-Null
    & robocopy.exe (Join-Path $BuildDir 'dist') $L.Dist /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed ($LASTEXITCODE)" }
    Write-Step ok "web pages installed at $($L.Dist)"
    Remove-Item -LiteralPath $BuildDir -Recurse -Force -ErrorAction SilentlyContinue
    exit 0
} catch { Write-Step FAIL "build: $($_.Exception.Message)"; exit 1 }
