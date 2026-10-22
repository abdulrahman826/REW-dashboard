# Backup/restore drill: data -> backup.ps1 -> mutate -> restore.ps1 -Yes -> original data is back. Also: a corrupted backup
# is refused with the live data untouched, a restore attempted against the running server is refused, a pre-restore copy
# exists, update.ps1 (and its roll-back) works, diagnose.ps1 hides secrets, and the scheduled backup task is registered
# for real (unique temporary name) with the right settings and run on demand. Temp home, free port, no elevation.
param([string]$HomeDir = (Join-Path $env:TEMP ("rinaaz-drill-" + [guid]::NewGuid().ToString('N').Substring(0, 8))), [int]$Port = 0, [switch]$KeepHome)
$ErrorActionPreference = 'Stop'
$ops = Split-Path $PSScriptRoot -Parent
. "$ops\common.ps1"
if ($Port -eq 0) { $Port = Get-FreePort }
$L = Get-RinaazLayout $HomeDir
$base = "http://127.0.0.1:$Port"
$script:failed = 0
$script:allOutput = New-Object Text.StringBuilder
$user = 'drillowner'
$taskName = 'RINAAZ-drill-backup-' + [guid]::NewGuid().ToString('N').Substring(0, 8)
$chars = [char[]]'abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'
$rng = [Security.Cryptography.RandomNumberGenerator]::Create()
$b = New-Object byte[] 20; $rng.GetBytes($b); $rng.Dispose()
$plainPw = -join ($b | ForEach-Object { $chars[$_ % $chars.Length] })
$securePw = ConvertTo-SecureString $plainPw -AsPlainText -Force

function Check([string]$Name, [bool]$Ok, [string]$Detail = '') { if ($Ok) { Write-Host "  PASS  $Name" } else { $script:failed++; Write-Host "  FAIL  $Name $Detail" } }
function Invoke-Ops([string]$Script, [hashtable]$Params) {
    $out = & "$ops\$Script" @Params *>&1 | Out-String
    $code = $LASTEXITCODE
    [void]$script:allOutput.Append($out)
    $out.TrimEnd().Split("`n") | ForEach-Object { Write-Host "    | $($_.TrimEnd())" }
    return $code
}
function Login { $s = $null; [void](Invoke-RestMethod -Uri "$base/api/login" -Method Post -ContentType 'application/json' -Body (@{ username = $user; password = $plainPw } | ConvertTo-Json -Compress) -SessionVariable s); return $s }
function Api([string]$Method, [string]$Path, $Body, $Session) {
    $p = @{ Uri = "$base$Path"; Method = $Method; ContentType = 'application/json'; TimeoutSec = 15; WebSession = $Session }
    if ($Body) { $p.Body = ($Body | ConvertTo-Json -Compress) }
    return Invoke-RestMethod @p
}
function New-Order($Session, [string]$Customer) {
    return Api 'Post' '/api/jobs' @{ customer_name = $Customer; order_date = '2026-10-21'; width_in = 12; height_in = 48; thickness_mm = 2; pieces = 2; weight_kg = 10; price_per_kg = 145; sheet_cost_per_kg = 70; scrap_per_kg = 33 } $Session
}
function Order-Names($Session) { return @((Api 'Get' '/api/jobs?limit=100' $null $Session).items | ForEach-Object { $_.customer } | Sort-Object) -join ',' }
function Backups { return @(Get-ChildItem -LiteralPath $L.backups -Filter 'rinaaz-*.db' -ErrorAction SilentlyContinue | Sort-Object Name) }

try {
    Write-Host "Backup/restore drill: home=$HomeDir port=$Port task=$taskName"
    Write-Host '== install, start, create data'
    $rc = Invoke-Ops 'install.ps1' @{ HomeDir = $HomeDir; Port = $Port; SkipBuild = $true; OwnerName = $user; OwnerPassword = $securePw }
    Check 'install exits 0' ($rc -eq 0)
    $rc = Invoke-Ops 'start.ps1' @{ HomeDir = $HomeDir }
    Check 'start exits 0' ($rc -eq 0)
    $s = Login
    $jobA = New-Order $s 'Test Customer A'
    $jobB = New-Order $s 'Test Customer B'
    $original = Order-Names $s
    Check 'two orders created' ($original -eq 'Test Customer A,Test Customer B') "($original)"

    Write-Host '== backup.ps1 (server running)'
    $rc = Invoke-Ops 'backup.ps1' @{ HomeDir = $HomeDir }
    Check 'backup exits 0' ($rc -eq 0)
    $bk = @(Backups)
    Check 'a backup file and its manifest exist' ($bk.Count -eq 1 -and (Test-Path -LiteralPath ($bk[0].FullName -replace '\.db$', '.json')))
    $bkName = $bk[0].Name
    $rc = (Invoke-RinaazCli $L @('verify-backup', $bkName)).Code
    Check 'backup verifies' ($rc -eq 0)
    Check 'backup.log written' ((Get-Content -LiteralPath (Join-Path $L.logs 'backup.log') -Raw) -match 'backup created and verified')

    Write-Host '== mutate through the API'
    [void](New-Order $s 'Test Customer C')
    [void](Api 'Post' "/api/jobs/$($jobA.id)/delete" @{ reason = 'drill: mutate after backup' } $s)
    $mutated = Order-Names $s
    Check 'data changed (A gone, C added)' ($mutated -eq 'Test Customer B,Test Customer C') "($mutated)"

    Write-Host '== a restore against the RUNNING server is refused by the CLI and changes nothing'
    $r = Invoke-RinaazCli $L @('restore', $bkName, '--yes')
    Write-Host "    | exit $($r.Code): $($r.Out)"
    Check 'cli restore refuses while the app is running' ($r.Code -eq 2 -and $r.Out -match 'in use')
    Check 'server still healthy and data unchanged' ((Wait-Health "$base/api/health" 5) -and (Order-Names (Login)) -eq $mutated)

    Write-Host '== corrupted backup is refused, live data untouched'
    $badName = 'rinaaz-20300101-000000.db'
    Copy-Item -LiteralPath (Join-Path $L.backups $bkName) -Destination (Join-Path $L.backups $badName)
    Copy-Item -LiteralPath (Join-Path $L.backups ($bkName -replace '\.db$', '.json')) -Destination (Join-Path $L.backups ($badName -replace '\.db$', '.json'))
    $fs = [IO.File]::Open((Join-Path $L.backups $badName), 'Open', 'ReadWrite'); $fs.Seek(4096, 'Begin') | Out-Null; $fs.WriteByte(0xFF); $fs.WriteByte(0x00); $fs.Close()
    $preBefore = @(Get-ChildItem -LiteralPath $L.backups -Filter 'pre-restore-*.db' -ErrorAction SilentlyContinue).Count
    $pidBefore = Get-ServerPid $L.PidFile
    $rc = Invoke-Ops 'restore.ps1' @{ HomeDir = $HomeDir; Name = $badName; Yes = $true }
    Check 'restore.ps1 exits non-zero for a corrupted backup' ($rc -ne 0) "(exit $rc)"
    Check 'refusal message says it was not used' ($script:allOutput.ToString() -match 'damaged or unusable')
    Check 'server was not even stopped (same pid) and data unchanged' ((Get-ServerPid $L.PidFile) -eq $pidBefore -and (Order-Names (Login)) -eq $mutated)
    Check 'no pre-restore copy was made for the refused restore' (@(Get-ChildItem -LiteralPath $L.backups -Filter 'pre-restore-*.db' -ErrorAction SilentlyContinue).Count -eq $preBefore)
    $rc = Invoke-Ops 'restore.ps1' @{ HomeDir = $HomeDir; Name = '..\..\evil.db'; Yes = $true }
    Check 'a path-like name is refused (exit 2)' ($rc -eq 2)
    $o = & cmd.exe /d /c "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$ops\restore.ps1`" -HomeDir `"$HomeDir`" -Name $bkName < nul 2>&1"      # stdin closed: no one can type RESTORE
    $rc = $LASTEXITCODE
    $o | ForEach-Object { Write-Host "    | $_" }
    Check 'without -Yes and no typed RESTORE nothing happens (exit 2)' ($rc -eq 2 -and (Order-Names (Login)) -eq $mutated)
    Remove-Item -LiteralPath (Join-Path $L.backups $badName), (Join-Path $L.backups ($badName -replace '\.db$', '.json'))

    Write-Host '== restore.ps1 -Yes'
    $rc = Invoke-Ops 'restore.ps1' @{ HomeDir = $HomeDir; Name = $bkName; Yes = $true }
    Check 'restore exits 0' ($rc -eq 0)
    Check 'server answers after the restore' ([bool](Wait-Health "$base/api/health" 10))
    $restored = Order-Names (Login)
    Check 'original data is back (A and B, no C)' ($restored -eq $original) "($restored)"
    $pre = @(Get-ChildItem -LiteralPath $L.backups -Filter 'pre-restore-*.db')
    Check 'pre-restore safety copy exists, is verified and was printed' ($pre.Count -eq 1 -and (Invoke-RinaazCli $L @('verify-backup', $pre[0].Name)).Code -eq 0 -and $script:allOutput.ToString().Contains($pre[0].Name))
    $preCheck = & $L.Python -c "import sqlite3,sys; print(sorted(r[0] for r in sqlite3.connect(sys.argv[1]).execute('select name from customers')))" $pre[0].FullName 2>&1
    Write-Host "    | customers in the pre-restore copy: $preCheck"
    Check 'the pre-restore copy holds the pre-restore (mutated) data (customer C)' ("$preCheck" -match 'Test Customer C')

    Write-Host '== update.ps1 (reuses the built web pages)'
    $rc = Invoke-Ops 'update.ps1' @{ HomeDir = $HomeDir; SkipBuild = $true }
    Check 'update exits 0' ($rc -eq 0)
    Check 'app.previous kept' (Test-Path -LiteralPath (Join-Path $HomeDir 'app.previous\backend\rinaaz\cli.py'))
    Check 'data intact and server healthy after update' ((Wait-Health "$base/api/health" 10) -and (Order-Names (Login)) -eq $original)
    $rc = Invoke-Ops 'update.ps1' @{ HomeDir = $HomeDir; SkipBuild = $true; TestForceFailure = $true }
    Check 'a failed update exits non-zero and says the previous version runs again' ($rc -ne 0 -and $script:allOutput.ToString() -match 'is running again')
    Check 'server healthy after the roll-back, data intact' ((Wait-Health "$base/api/health" 10) -and (Order-Names (Login)) -eq $original)

    Write-Host '== diagnose.ps1'
    $secret = (Read-EnvFile $L.EnvFile)['RINAAZ_SECRET']
    $rc = Invoke-Ops 'diagnose.ps1' @{ HomeDir = $HomeDir }
    $repText = [IO.File]::ReadAllText((Get-ChildItem -LiteralPath $L.logs -Filter 'diagnose-*.txt' | Select-Object -First 1).FullName)
    Check 'diagnose exits 0; report has health JSON, listener and doctor sections' ($rc -eq 0 -and $repText -match 'health: \{' -and $repText -match 'listener: 127' -and $repText -match 'schema version')
    Check 'report lacks the secret' (-not $repText.Contains($secret))
    $rc = Invoke-Ops 'stop.ps1' @{ HomeDir = $HomeDir }        # the running server keeps its log open, so plant secrets after stopping it
    Add-Content -LiteralPath $L.Log -Value "drill line: RINAAZ_SECRET=$secret and password=hunter2-drill and Authorization: Bearer abc123"
    Start-Sleep -Seconds 1
    $rc = Invoke-Ops 'diagnose.ps1' @{ HomeDir = $HomeDir }
    $repText = [IO.File]::ReadAllText((Get-ChildItem -LiteralPath $L.logs -Filter 'diagnose-*.txt' | Sort-Object LastWriteTime | Select-Object -Last 1).FullName)
    Check 'a stopped server is reported, the planted log line is in the report but its secrets are redacted' ($rc -eq 0 -and $repText -match 'drill line' -and $repText -match 'health: no answer' -and -not $repText.Contains($secret) -and -not $repText.Contains('hunter2-drill') -and -not $repText.Contains('abc123') -and -not $repText.Contains($plainPw))

    Write-Host "== scheduled backup task (real registration, temporary name $taskName)"
    $rc = Invoke-Ops 'backup-task-install.ps1' @{ HomeDir = $HomeDir; TaskName = $taskName; DryRun = $true }
    Check 'dry run changes nothing' ($rc -eq 0 -and -not (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue))
    $rc = Invoke-Ops 'backup-task-install.ps1' @{ HomeDir = $HomeDir; TaskName = $taskName }
    Check 'backup-task-install exits 0' ($rc -eq 0)
    $t = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    Check 'action runs the copy in <home>\ops, not the repository' ($t.Actions[0].Arguments -like "*`"$HomeDir\ops\backup.ps1`"*" -and $t.Actions[0].Arguments -notlike "*$ops*")
    Check 'task exists with a daily 22:00 trigger' ($t -and $t.Triggers[0].CimClass.CimClassName -eq 'MSFT_TaskDailyTrigger' -and ([datetime]$t.Triggers[0].StartBoundary).ToString('HH:mm') -eq '22:00')
    Check 'StartWhenAvailable (run after a missed start), battery ok, IgnoreNew' ($t.Settings.StartWhenAvailable -and -not $t.Settings.DisallowStartIfOnBatteries -and $t.Settings.MultipleInstances -eq 'IgnoreNew')
    $before = @((Backups).Name)
    Start-ScheduledTask -TaskName $taskName
    $deadline = (Get-Date).AddSeconds(60)
    while (@((Backups).Name | Where-Object { $before -notcontains $_ }).Count -eq 0 -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 500 }
    Start-Sleep -Seconds 2
    Check 'running the task on demand created a new backup' (@((Backups).Name | Where-Object { $before -notcontains $_ }).Count -ge 1)
    Check 'last task result is 0' ((Get-ScheduledTaskInfo -TaskName $taskName).LastTaskResult -eq 0) "($((Get-ScheduledTaskInfo -TaskName $taskName).LastTaskResult))"
    $rc = Invoke-Ops 'task-uninstall.ps1' @{ TaskName = @($taskName) }
    Check 'task-uninstall removes it' ($rc -eq 0 -and -not (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue))

    Write-Host '== uninstall.ps1 keeps data, then -PurgeData needs the typed text'
    $rc = Invoke-Ops 'uninstall.ps1' @{ HomeDir = $HomeDir; ServerTaskName = 'RINAAZ-drill-none'; BackupTaskName = 'RINAAZ-drill-none2'; FirewallRuleName = 'RINAAZ-drill-none' }
    Check 'uninstall exits 0' ($rc -eq 0)
    Check 'app, venv and pid dir removed; data, backups and config kept' (-not (Test-Path (Join-Path $HomeDir 'app')) -and -not (Test-Path (Join-Path $HomeDir 'venv')) -and (Test-Path $L.Db) -and (Test-Path $L.EnvFile) -and (Backups).Count -ge 1)
    Check 'server stopped by uninstall' (-not (Get-Listener $Port))
    $rc = Invoke-Ops 'uninstall.ps1' @{ HomeDir = $HomeDir; PurgeData = $true; ConfirmText = 'wrong' }
    Check '-PurgeData with the wrong text is cancelled and deletes nothing' ($rc -eq 2 -and (Test-Path $L.Db))
    $rc = Invoke-Ops 'uninstall.ps1' @{ HomeDir = $HomeDir; PurgeData = $true; ConfirmText = 'DELETE ALL DATA'; ServerTaskName = 'RINAAZ-drill-none'; BackupTaskName = 'RINAAZ-drill-none2'; FirewallRuleName = 'RINAAZ-drill-none' }
    Check '-PurgeData with the typed text deletes everything' ($rc -eq 0 -and -not (Test-Path -LiteralPath $HomeDir))

    Write-Host '== secret hygiene'
    Check 'secret and password appear in no script output' (-not $script:allOutput.ToString().Contains($secret) -and -not $script:allOutput.ToString().Contains($plainPw))
} catch {
    $script:failed++
    Write-Host "  FAIL  drill aborted: $($_.Exception.Message)  at line $($_.InvocationInfo.ScriptLineNumber)"
} finally {
    Write-Host '== cleanup'
    try { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue } catch { }
    try { if (Test-Path -LiteralPath $L.PidFile) { & "$ops\stop.ps1" -HomeDir $HomeDir *>&1 | Out-Null } } catch { }
    if (-not $KeepHome -and (Test-Path -LiteralPath $HomeDir)) { Remove-Item -LiteralPath $HomeDir -Recurse -Force -ErrorAction SilentlyContinue }
    Write-Host "  home exists: $(Test-Path -LiteralPath $HomeDir); temporary task exists: $([bool](Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue))"
    $plainPw = $null
}
if ($script:failed -eq 0) { Write-Host 'BACKUP/RESTORE DRILL: PASS'; exit 0 } else { Write-Host "BACKUP/RESTORE DRILL: FAIL ($($script:failed) checks)"; exit 1 }
