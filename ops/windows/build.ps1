# Build the frontend in a temp folder (no node_modules inside OneDrive) and copy dist to <home>\app\frontend\dist.
param([string]$HomeDir, [string]$BuildDir = (Join-Path $env:TEMP 'rinaaz-build'))
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
$L = Get-RinaazLayout (Get-RinaazHome $HomeDir)
try {
    # the build folder is emptied with Remove-Item -Recurse: only ever a folder inside %TEMP% or <home>\build
    $bd = [IO.Path]::GetFullPath($BuildDir).TrimEnd('\')
    $inside = { param($root) $r = [IO.Path]::GetFullPath($root).TrimEnd('\') + '\'; $bd.StartsWith($r, [StringComparison]::OrdinalIgnoreCase) -and $bd.Length -gt $r.Length }
    $repo = $L.Repo.TrimEnd('\')
    $repoRelated = ($bd -ieq $repo) -or $bd.StartsWith($repo + '\', [StringComparison]::OrdinalIgnoreCase) -or $repo.StartsWith($bd + '\', [StringComparison]::OrdinalIgnoreCase)
    if ($repoRelated -or -not ((& $inside $env:TEMP) -or (& $inside (Join-Path $L.Home 'build')))) {
        Write-Step FAIL "refusing to build in '$BuildDir': that folder is emptied first, so it must be inside $env:TEMP or $(Join-Path $L.Home 'build'), and never the repository, a drive root or a folder containing the repository."
        exit 1
    }
    $BuildDir = $bd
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
