# Remove the RINAAZ program, scheduled tasks, firewall rule and virtual environment.
# Data, backups and configuration are KEPT unless -PurgeData is given AND the confirmation text is typed.
param([string]$HomeDir, [switch]$PurgeData, [string]$ConfirmText,
      [string]$ServerTaskName = 'RINAAZ Server', [string]$BackupTaskName = 'RINAAZ Backup', [string]$FirewallRuleName = 'RINAAZ Dashboard (LAN)')
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
$L = Get-RinaazLayout (Get-RinaazHome $HomeDir)
try {
    if (-not (Test-Path -LiteralPath $L.Home)) { Write-Step skip "nothing installed at $($L.Home)"; exit 0 }
    if ($PurgeData) {
        $word = 'DELETE ALL DATA'
        if (-not $ConfirmText) { try { $ConfirmText = Read-Host "-PurgeData permanently deletes the database, ALL backups and the configuration in $($L.Home). Type $word to continue" } catch { } }
        if ($ConfirmText -cne $word) { Write-Step skip 'cancelled; nothing was changed.'; exit 2 }
        if (-not ((Test-Path -LiteralPath $L.EnvFile) -or (Test-Path -LiteralPath $L.app)) -or $L.Home.TrimEnd('\').Length -lt 12) {
            Write-Step FAIL "$($L.Home) does not look like a RINAAZ installation folder; refusing to delete it."; exit 1
        }
    }
    $bad = 0
    & "$PSScriptRoot\stop.ps1" -HomeDir $L.Home; if ($LASTEXITCODE -ne 0) { $bad++ }
    & "$PSScriptRoot\task-uninstall.ps1" -TaskName $ServerTaskName, $BackupTaskName; if ($LASTEXITCODE -ne 0) { $bad++ }
    & "$PSScriptRoot\firewall.ps1" -HomeDir $L.Home -Remove -RuleName $FirewallRuleName; if ($LASTEXITCODE -ne 0) { $bad++ }

    if ($PurgeData) {
        Remove-Item -LiteralPath $L.Home -Recurse -Force
        Write-Step ok "everything under $($L.Home) was deleted"
    } else {
        foreach ($n in 'app', 'app.previous', 'venv', 'run', 'ops') {
            $d = Join-Path $L.Home $n
            if (Test-Path -LiteralPath $d) { Remove-Item -LiteralPath $d -Recurse -Force; Write-Step ok "removed $d" }
        }
        Write-Step ok "kept: data ($($L.data)), backups ($($L.backups)), logs and config ($($L.config)). Install again later with install.ps1; use -PurgeData to delete these too."
    }
    if ($bad) { Write-Step WARN 'some parts could not be removed (see above); the rest is done.'; exit 1 }
    exit 0
} catch { Write-Step FAIL "uninstall: $($_.Exception.Message)"; exit 1 }
