# Restore the database from a backup (offline: the server is stopped first). The current database is saved as a
# pre-restore-*.db copy in the backups folder. If the restore fails, the old database is untouched and the server
# is started again on it.
param([string]$HomeDir, [int]$Port, [string]$Name, [switch]$Yes)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
$L = Get-RinaazLayout (Get-RinaazHome $HomeDir)
$ops = @{ HomeDir = $L.Home }
function Start-Again {
    $a = @{ HomeDir = $L.Home }
    if ($script:Port) { $a.Port = $script:Port }
    & "$PSScriptRoot\start.ps1" @a
    return $LASTEXITCODE
}
try {
    if (-not (Test-Path -LiteralPath $L.EnvFile) -or -not (Test-Path -LiteralPath $L.Python)) { Write-Step FAIL "not installed at $($L.Home); run install.ps1 first."; exit 1 }
    $cfg = Read-EnvFile $L.EnvFile
    $p = if ($Port) { $Port } elseif ($cfg['RINAAZ_PORT']) { [int]$cfg['RINAAZ_PORT'] } else { 8000 }

    if (-not $Name) {
        Write-Step FAIL 'tell me which backup: restore.ps1 -Name <file>. The available backups are:'
        $r = Invoke-RinaazCli $L @('list-backups')
        $r.Out -split "`n" | ForEach-Object { Write-Host "    $_" }
        exit 2
    }
    if ($Name -notmatch '^(rinaaz|pre-restore)-[0-9]{8}-[0-9]{6}(-[0-9]+)?\.db$') { Write-Step FAIL "'$Name' is not a backup file name (expected rinaaz-YYYYMMDD-HHMMSS.db, as listed by list-backups)."; exit 2 }
    $file = Join-Path $L.backups $Name
    if (-not (Test-Path -LiteralPath $file)) { Write-Step FAIL "backup $Name was not found in $($L.backups)."; exit 2 }

    $v = Invoke-RinaazCli $L @('verify-backup', $Name)
    if ($v.Code -ne 0) { Write-Step FAIL "backup $Name is damaged or unusable and was NOT used: $($v.Out). The current database is untouched."; exit 1 }
    $item = Get-Item -LiteralPath $file
    Write-Step ok "backup checked: $($v.Out)"
    Write-Step info ("file {0}, {1:N0} bytes, written {2:yyyy-MM-dd HH:mm:ss}" -f $item.Name, $item.Length, $item.LastWriteTime)

    if (-not $Yes) {
        $answer = ''
        try { $answer = Read-Host "This replaces the current database with $Name (a copy of the current one is kept). Type RESTORE to continue" } catch { }
        if ($answer -cne 'RESTORE') { Write-Step skip 'cancelled; nothing was changed.'; exit 2 }
    }

    $wasRunning = [bool](Get-ServerPid $L.PidFile)
    & "$PSScriptRoot\stop.ps1" @ops
    if ($LASTEXITCODE -ne 0) { Write-Step FAIL 'could not stop the server; nothing was changed.'; exit 1 }

    $r = Invoke-RinaazCli $L @('restore', $Name, '--yes')
    if ($r.Code -ne 0) {
        Write-Step FAIL "the restore did not happen: $($r.Out). The previous database is untouched."
        $rc = Start-Again
        if ($rc -eq 0) { Write-Step ok 'the server was started again on the previous database' } else { Write-Step FAIL 'the server could not be started again; run start.ps1 and read its message.' }
        exit 1
    }
    Write-Step ok $r.Out
    $pre = ''
    if ($r.Out -match 'saved as (.+)$') { $pre = $Matches[1].Trim() }

    $rc = Start-Again
    $h = Wait-Health "http://127.0.0.1:$p/api/health" 15
    if ($rc -ne 0 -or -not $h) {
        Write-Step FAIL "restored, but the server does not answer. Your previous database is saved as: $pre . Run diagnose.ps1 and send the report to your maintainer."
        exit 1
    }
    Write-Step ok "server is running again on the restored data (schema version $($h.schema_version))"
    if ($pre) { Write-Step info "the database from before the restore is saved as: $pre" }
    exit 0
} catch { Write-Step FAIL "restore: $($_.Exception.Message)"; exit 1 }
