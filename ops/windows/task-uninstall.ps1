# Remove the RINAAZ scheduled tasks (server and backup). Safe to repeat.
param([string[]]$TaskName = @('RINAAZ Server', 'RINAAZ Backup'), [switch]$DryRun)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
$bad = 0
foreach ($n in $TaskName) {
    try {
        $t = Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue
        if (-not $t) { Write-Step skip "task '$n' is not installed"; continue }
        if ($DryRun) { Write-Step info "dry run: would run Unregister-ScheduledTask -TaskName '$n' -Confirm:`$false"; continue }
        Stop-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $n -Confirm:$false
        Write-Step ok "task '$n' removed"
    } catch { $bad++; Write-Step FAIL "could not remove task '$n': $($_.Exception.Message). A start-up task may need an Administrator PowerShell." }
}
if ($bad) { exit 1 } else { exit 0 }
