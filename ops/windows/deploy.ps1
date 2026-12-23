# Copy backend/ into <home>\app\backend and ops\windows into <home>\ops (what the scheduled tasks run), write VERSION, install requirements into the venv.
param([string]$HomeDir)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
$L = Get-RinaazLayout (Get-RinaazHome $HomeDir)
try {
    if (-not (Test-Path -LiteralPath $L.Python)) { Write-Step FAIL "no virtual environment at $($L.venv); run install.ps1 first."; exit 1 }
    New-Item -ItemType Directory -Force -Path $L.Backend | Out-Null
    & robocopy.exe (Join-Path $L.Repo 'backend') $L.Backend /MIR /XD tests __pycache__ .pytest_cache /XF '*.db' '*.db-wal' '*.db-shm' '*.pyc' /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed ($LASTEXITCODE)" }
    Write-Step ok "backend copied to $($L.Backend)"
    Sync-Ops $L
    $ver = $null
    # a downloaded ZIP is not a git checkout: git's complaint about that would end this script (ErrorActionPreference Stop)
    if ((Test-Path -LiteralPath (Join-Path $L.Repo '.git')) -and (Get-Command git -ErrorAction SilentlyContinue)) { $ver = (& git -C $L.Repo rev-parse --short HEAD 2>$null) }
    if (-not $ver) { $ver = Get-Date -Format 'yyyyMMdd-HHmmss' }
    [IO.File]::WriteAllText((Join-Path $L.Home 'app\VERSION'), "$ver`r`n")
    Write-Step ok "version $ver"
    if ((Invoke-Native $L.Python @('-m', 'pip', 'install', '--disable-pip-version-check', '-q', '-r', (Join-Path $L.Backend 'requirements.txt'))) -ne 0) {
        Write-Step FAIL 'pip install failed (is the internet connection working?). See the messages above.'; exit 1
    }
    Write-Step ok 'Python packages installed'
    exit 0
} catch { Write-Step FAIL "deploy: $($_.Exception.Message)"; exit 1 }
