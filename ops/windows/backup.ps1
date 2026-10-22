# Make a verified backup, prune old ones, log to logs\backup.log. Exit 0 only when everything worked.
param([string]$HomeDir)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
$L = Get-RinaazLayout (Get-RinaazHome $HomeDir)
$logFile = Join-Path $L.logs 'backup.log'
function Log([string]$Level, [string]$Text) {
    Write-Step $Level $Text
    try { Add-Content -LiteralPath $logFile -Value ("{0} [{1}] {2}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Level, $Text) -Encoding UTF8 } catch { }
}
try {
    if (-not (Test-Path -LiteralPath $L.EnvFile) -or -not (Test-Path -LiteralPath $L.Python)) { Write-Step FAIL "not installed at $($L.Home); run install.ps1 first."; exit 1 }
    New-Item -ItemType Directory -Force -Path $L.logs | Out-Null
    $r = Invoke-RinaazCli $L @('backup')
    foreach ($line in ($r.Out -split "`n")) { if ($line) { Log $(if ($r.Code -eq 0) { 'info' } else { 'WARN' }) $line } }
    if ($r.Code -ne 0) { Log FAIL 'the backup failed (see above); the database was not changed. Nothing newer than the last good backup exists.'; exit 1 }
    Log ok 'backup created and verified'
    $r = Invoke-RinaazCli $L @('prune')
    foreach ($line in ($r.Out -split "`n")) { if ($line) { Log info $line } }
    if ($r.Code -ne 0) { Log FAIL 'pruning old backups failed (the new backup is fine)'; exit 1 }
    exit 0
} catch { Log FAIL "backup: $($_.Exception.Message)"; exit 1 }
