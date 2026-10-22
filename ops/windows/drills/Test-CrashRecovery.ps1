# Crash-recovery drill. Scenario A: the per-user "At log on" scheduled task (registered for real under a unique temporary
# name) starts the server; the server process is killed by its recorded PID; the task must bring it
# back (timed; limit 2 minutes). Scenario B: the same crash recovered by running start.ps1 (stale pid file). Also checks the
# task settings, "IgnoreNew", the dry run and the non-elevated refusal of -AtStartup. Temp home, free port, no elevation.
param([string]$HomeDir = (Join-Path $env:TEMP ("rinaaz-drill-" + [guid]::NewGuid().ToString('N').Substring(0, 8))), [int]$Port = 0, [switch]$KeepHome, [int]$LimitSec = 120)
$ErrorActionPreference = 'Stop'
$ops = Split-Path $PSScriptRoot -Parent
. "$ops\common.ps1"
if ($Port -eq 0) { $Port = Get-FreePort }
$L = Get-RinaazLayout $HomeDir
$base = "http://127.0.0.1:$Port"
$script:failed = 0
$user = 'drillowner'
$taskName = 'RINAAZ-drill-server-' + [guid]::NewGuid().ToString('N').Substring(0, 8)
$chars = [char[]]'abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'
$rng = [Security.Cryptography.RandomNumberGenerator]::Create()
$b = New-Object byte[] 20; $rng.GetBytes($b); $rng.Dispose()
$securePw = ConvertTo-SecureString (-join ($b | ForEach-Object { $chars[$_ % $chars.Length] })) -AsPlainText -Force

function Check([string]$Name, [bool]$Ok, [string]$Detail = '') { if ($Ok) { Write-Host "  PASS  $Name" } else { $script:failed++; Write-Host "  FAIL  $Name $Detail" } }
function Invoke-Ops([string]$Script, [hashtable]$Params) {
    $out = & "$ops\$Script" @Params *>&1 | Out-String
    $code = $LASTEXITCODE
    $out.TrimEnd().Split("`n") | ForEach-Object { Write-Host "    | $($_.TrimEnd())" }
    $script:lastOut = $out
    return $code
}
# Wait until the server answers with a pid (from the pid file) different from $OldPid; returns seconds or -1.
function Wait-NewServer([int]$OldPid, [int]$Limit) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    while ($sw.Elapsed.TotalSeconds -lt $Limit) {
        $np = Get-ServerPid $L.PidFile
        if ($np -and $np -ne $OldPid) {
            try { if ((Invoke-RestMethod -Uri "$base/api/health" -TimeoutSec 2).status -eq 'ok') { return [math]::Round($sw.Elapsed.TotalSeconds, 1) } } catch { }
        }
        Start-Sleep -Milliseconds 1000
    }
    return -1
}
function Kill-Recorded([int]$ServerPid) {          # only the PID recorded in the pid file, never a name match
    Stop-Process -Id $ServerPid -Force
    $d = (Get-Date).AddSeconds(10)
    while ((Test-ServerPid $ServerPid) -and (Get-Date) -lt $d) { Start-Sleep -Milliseconds 200 }
}

try {
    Write-Host "Crash-recovery drill: home=$HomeDir port=$Port task=$taskName"
    $rc = Invoke-Ops 'install.ps1' @{ HomeDir = $HomeDir; Port = $Port; SkipBuild = $true; OwnerName = $user; OwnerPassword = $securePw }
    Check 'install exits 0' ($rc -eq 0)

    Write-Host '== task-install.ps1: dry run, refusal of -AtStartup without elevation, real per-user registration'
    $rc = Invoke-Ops 'task-install.ps1' @{ HomeDir = $HomeDir; Port = $Port; TaskName = $taskName; DryRun = $true }
    Check 'dry run exits 0, names the settings, registers nothing' ($rc -eq 0 -and $script:lastOut -match 'restart on failure every 1 minute' -and -not (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue))
    $rc = Invoke-Ops 'task-install.ps1' @{ HomeDir = $HomeDir; Port = $Port; TaskName = $taskName; AtStartup = $true; DryRun = $true }
    Check '-AtStartup dry run prints the elevated command' ($rc -eq 0 -and $script:lastOut -match 'Get-Credential' -and $script:lastOut -match 'Administrator')
    if (Test-Admin) { Write-Host '  SKIP  non-elevated refusal of -AtStartup (this session IS elevated)' }
    else {
        $rc = Invoke-Ops 'task-install.ps1' @{ HomeDir = $HomeDir; Port = $Port; TaskName = $taskName; AtStartup = $true }
        Check '-AtStartup without elevation is refused with a clear message' ($rc -eq 1 -and $script:lastOut -match 'needs Administrator' -and -not (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue))
    }
    $rc = Invoke-Ops 'task-install.ps1' @{ HomeDir = $HomeDir; Port = $Port; TaskName = $taskName }
    Check 'task-install exits 0' ($rc -eq 0)
    $t = Get-ScheduledTask -TaskName $taskName
    $s = $t.Settings
    Check 'trigger: at log on of the current user' ($t.Triggers.Count -eq 2 -and $t.Triggers[0].CimClass.CimClassName -eq 'MSFT_TaskLogonTrigger')
    Check 'runs as the current user, not elevated' ($t.Principal.RunLevel -eq 'Limited' -and $t.Principal.UserId -like "*$env:USERNAME")
    Check 'restart on failure: every 1 minute, 5 times' ($s.RestartCount -eq 5 -and $s.RestartInterval -eq 'PT1M')
    Check 'no time limit' ($s.ExecutionTimeLimit -eq 'PT0S')
    Check 'trigger repeats every minute (what actually restarts a crashed server)' ($t.Triggers[1].Repetition.Interval -eq 'PT1M')
    Check 'MultipleInstances = IgnoreNew' ($s.MultipleInstances -eq 'IgnoreNew')
    Check 'start when available, battery friendly off (runs on battery)' ($s.StartWhenAvailable -and -not $s.DisallowStartIfOnBatteries -and -not $s.StopIfGoingOnBatteries)
    $args0 = $t.Actions[0].Arguments
    Check 'action runs the copy in <home>\ops, not the repository' ($args0 -like "*`"$HomeDir\ops\start.ps1`"*" -and $args0 -notlike "*$ops*")
    Check 'action: hidden powershell, start.ps1 -Foreground -Scheduled' ($t.Actions[0].Execute -eq 'powershell.exe' -and $args0 -match '-WindowStyle Hidden' -and $args0 -match 'start\.ps1' -and $args0 -match '-Foreground -Scheduled' -and $args0 -match '-NoProfile -ExecutionPolicy Bypass')

    Write-Host '== Scenario A: task starts the server, kill the recorded PID, the task starts it again'
    Start-ScheduledTask -TaskName $taskName
    $h = Wait-Health "$base/api/health" 60
    Check 'task started the server (healthy)' ([bool]$h)
    $pid1 = Get-ServerPid $L.PidFile
    Write-Host "    | server pid (from pid file) = $pid1"
    Start-ScheduledTask -TaskName $taskName      # a second start request while running must be ignored
    Start-Sleep -Seconds 4
    Check 'IgnoreNew: a second start request leaves the same single server' ((Get-ServerPid $L.PidFile) -eq $pid1 -and @(Get-NetTCPConnection -State Listen -LocalPort $Port).Count -eq 1)
    Kill-Recorded $pid1
    Write-Host "    | killed pid $pid1 at $(Get-Date -Format 'HH:mm:ss'); waiting up to $LimitSec s for the task to restart it"
    Check 'the server is down right after the kill' (-not (Test-ServerPid $pid1))
    $secs = Wait-NewServer $pid1 $LimitSec
    Write-Host "    | recovery via the scheduled task took $secs s (-1 = not recovered)"
    Check "scheduled task (every-minute trigger) recovered the server within $LimitSec s" ($secs -ge 0) "(waited $LimitSec s)"
    $pid2 = Get-ServerPid $L.PidFile
    $info = Get-ScheduledTaskInfo -TaskName $taskName
    Write-Host "    | task state=$((Get-ScheduledTask -TaskName $taskName).State) lastResult=$($info.LastTaskResult) new server pid=$pid2"
    Check 'the new server is a new process on the same port' ($pid2 -and $pid2 -ne $pid1)

    Write-Host '== stop the server gracefully and remove the task'
    $rc = Invoke-Ops 'stop.ps1' @{ HomeDir = $HomeDir }
    Check 'stop exits 0' ($rc -eq 0)
    Write-Host '    | waiting 75 s: the repeating trigger must NOT revive a server stopped on purpose'
    Start-Sleep -Seconds 75
    Check 'an intentional stop is respected by the scheduled task (nothing listening 75 s later)' (-not (Get-Listener $Port) -and -not (Get-ServerPid $L.PidFile))
    $rc = Invoke-Ops 'task-uninstall.ps1' @{ TaskName = @($taskName) }
    Check 'task removed' ($rc -eq 0 -and -not (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue))

    Write-Host '== Scenario B: crash with no task, start.ps1 recovers (stale pid file)'
    $rc = Invoke-Ops 'start.ps1' @{ HomeDir = $HomeDir }
    Check 'start exits 0' ($rc -eq 0)
    $pid3 = Get-ServerPid $L.PidFile
    Kill-Recorded $pid3
    Check 'a stale pid file remains after the hard kill' (Test-Path -LiteralPath $L.PidFile)
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $rc = Invoke-Ops 'start.ps1' @{ HomeDir = $HomeDir }
    $secsB = [math]::Round($sw.Elapsed.TotalSeconds, 1)
    Write-Host "    | recovery via start.ps1 took $secsB s"
    Check 'start.ps1 cleans the stale pid file and recovers' ($rc -eq 0 -and $script:lastOut -match 'stale pid file' -and (Wait-Health "$base/api/health" 5) -and (Get-ServerPid $L.PidFile) -ne $pid3)
    $rc = Invoke-Ops 'stop.ps1' @{ HomeDir = $HomeDir }
    Check 'final stop exits 0' ($rc -eq 0)
} catch {
    $script:failed++
    Write-Host "  FAIL  drill aborted: $($_.Exception.Message)  at line $($_.InvocationInfo.ScriptLineNumber)"
} finally {
    Write-Host '== cleanup'
    try { & "$ops\stop.ps1" -HomeDir $HomeDir *>&1 | Out-Null } catch { }
    try { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue } catch { }
    if (-not $KeepHome -and (Test-Path -LiteralPath $HomeDir)) { Remove-Item -LiteralPath $HomeDir -Recurse -Force -ErrorAction SilentlyContinue }
    Write-Host "  home exists: $(Test-Path -LiteralPath $HomeDir); temporary task exists: $([bool](Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue)); listener on port: $([bool](Get-Listener $Port))"
}
if ($script:failed -eq 0) { Write-Host 'CRASH RECOVERY DRILL: PASS'; exit 0 } else { Write-Host "CRASH RECOVERY DRILL: FAIL ($($script:failed) checks)"; exit 1 }
