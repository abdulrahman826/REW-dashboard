# Register the daily "RINAAZ Backup" task (22:00, runs as soon as possible after a missed start). No elevation needed:
# it runs as the current user while that user is logged on (and catches up at the next log on).
param([string]$HomeDir, [string]$TaskName = 'RINAAZ Backup', [string]$At = '22:00', [switch]$DryRun)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
try {
    $L = Get-RinaazLayout (Get-RinaazHome $HomeDir)
    $me = "$env:USERDOMAIN\$env:USERNAME"
    $argText = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $L.Ops 'backup.ps1') + '" -HomeDir "' + $L.Home + '"'
    Write-Step info "task '$TaskName': daily at $At as $me"
    Write-Step info "action:   powershell.exe $argText"
    Write-Step info 'settings: start when available (catch up after a missed run); runs on battery; one instance at a time; 1 hour limit'
    if ($DryRun) { Write-Step ok 'dry run only: nothing was changed'; exit 0 }
    Sync-Ops $L                                   # the task runs the copy in <home>\ops, not the repository
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $argText -WorkingDirectory $L.Home
    $trigger = New-ScheduledTaskTrigger -Daily -At $At
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 1)
    $principal = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
    $existed = [bool](Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue)
    [void](Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force)
    Write-Step ok ("task '$TaskName' " + $(if ($existed) { 'replaced' } else { 'registered' }) + " (daily $At)")
    exit 0
} catch { Write-Step FAIL "backup-task-install: $($_.Exception.Message)"; exit 1 }
