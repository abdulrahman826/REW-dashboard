# Register the "RINAAZ Server" scheduled task: start the server at log on (default, no elevation) or at system
# start-up (-AtStartup: elevated, asks for the Windows password so it runs whether or not anyone is logged on).
# -DryRun prints exactly what would be registered and changes nothing.
param([string]$HomeDir, [int]$Port, [string]$TaskName = 'RINAAZ Server', [switch]$AtStartup, [switch]$DryRun)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
try {
    $L = Get-RinaazLayout (Get-RinaazHome $HomeDir)
    $me = "$env:USERDOMAIN\$env:USERNAME"
    $argText = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $L.Ops 'start.ps1') + '" -Foreground -Scheduled -HomeDir "' + $L.Home + '"'
    if ($Port) { $argText += " -Port $Port" }
    $when = if ($AtStartup) { 'at system start-up (runs whether or not anyone is logged on)' } else { "when $me logs on" }

    Write-Step info "task '$TaskName': start the server $when"
    Write-Step info "action:   powershell.exe $argText"
    Write-Step info 'settings: restart on failure every 1 minute, up to 5 times; a second trigger runs the task every minute (a crashed server is started again, a running one is left alone); no time limit; a second instance is ignored; start when available; runs on battery'
    if ($DryRun) {
        if ($AtStartup) {
            Write-Step info 'dry run: would ask for the Windows password with Get-Credential and register with Register-ScheduledTask -User <you> -Password <asked> -RunLevel Highest'
            Write-Step info 'this needs an elevated (Administrator) PowerShell'
        } else { Write-Step info "dry run: would register it with Register-ScheduledTask for $me (RunLevel Limited, LogonType Interactive); no elevation needed" }
        Write-Step ok 'dry run only: nothing was changed'; exit 0
    }
    if ($AtStartup -and -not (Test-Admin)) {
        Write-Step FAIL 'registering a start-up task needs Administrator rights. Open PowerShell with "Run as administrator" and run this again, or leave out -AtStartup to start at log on instead.'
        exit 1
    }

    Sync-Ops $L                                   # the task runs the copy in <home>\ops, not the repository
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $argText -WorkingDirectory $L.Home
    $settings = New-ScheduledTaskSettingsSet -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) `
        -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    # Task Scheduler's own restart-on-failure does not fire when the program exits with a non-zero code (proven by the crash
    # drill), so a second trigger runs the task every minute: while the server runs the new instance is ignored (IgnoreNew),
    # after a crash the server is started again within a minute. stop.ps1 leaves a flag so a deliberate stop is respected.
    $watch = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 1) -RepetitionDuration (New-TimeSpan -Days 3650)
    $existed = [bool](Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue)
    if ($AtStartup) {
        $cred = Get-Credential -UserName $me -Message 'Windows password of this account (stored by Windows Task Scheduler, never by RINAAZ)'
        $trigger = New-ScheduledTaskTrigger -AtStartup
        [void](Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger @($trigger, $watch) -Settings $settings -RunLevel Highest `
            -User $cred.UserName -Password $cred.GetNetworkCredential().Password -Force)
    } else {
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $me
        $principal = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
        [void](Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger @($trigger, $watch) -Settings $settings -Principal $principal -Force)
    }
    Write-Step ok ("task '$TaskName' " + $(if ($existed) { 'replaced' } else { 'registered' }) + " ($when)")
    Write-Step info "start it now: Start-ScheduledTask -TaskName '$TaskName'   (or start.ps1)"
    exit 0
} catch { Write-Step FAIL "task-install: $($_.Exception.Message)"; exit 1 }
