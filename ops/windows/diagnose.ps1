# One text report for a maintainer: versions, paths, health, listener, tasks, firewall rule, doctor, recent log lines
# (secret-looking values redacted), disk space. Saved as logs\diagnose-<time>.txt. Read-only; never prints the secret.
param([string]$HomeDir, [int]$Port, [string]$TaskName = 'RINAAZ Server', [string]$BackupTaskName = 'RINAAZ Backup', [string]$RuleName = 'RINAAZ Dashboard (LAN)')
$ErrorActionPreference = 'Continue'
. "$PSScriptRoot\common.ps1"
$L = Get-RinaazLayout (Get-RinaazHome $HomeDir)
$cfg = Read-EnvFile $L.EnvFile
$secrets = @($cfg.GetEnumerator() | Where-Object { $_.Key -match '(?i)SECRET|PASSWORD|TOKEN|KEY' -and $_.Value.Length -ge 6 } | ForEach-Object { $_.Value })
$out = New-Object Collections.Generic.List[string]
function Redact([string]$Text) {
    foreach ($s in $secrets) { $Text = $Text.Replace($s, '[REDACTED]') }
    $Text = [regex]::Replace($Text, '(?i)(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+', '$1 [REDACTED]')
    return [regex]::Replace($Text, '(?i)((?:secret|password|passwd|token|api[_-]?key|authorization)[A-Za-z0-9_]*["'']?\s*[=:]\s*)("[^"]*"|''[^'']*''|\S+)', '$1[REDACTED]')
}
function Add([string]$Text) { $out.Add((Redact $Text)) }
function Section([string]$Title) { $out.Add(''); $out.Add("=== $Title ===") }

Section 'general'
Add "created: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
Add "windows: $([Environment]::OSVersion.VersionString), powershell $($PSVersionTable.PSVersion), user $env:USERNAME, elevated $(Test-Admin)"
Add "home: $($L.Home)"
Add "app version: $(if (Test-Path -LiteralPath (Join-Path $L.app 'VERSION')) { Get-Content -LiteralPath (Join-Path $L.app 'VERSION') -TotalCount 1 } else { 'not installed' })"
if (Test-Path -LiteralPath $L.Python) { Add "python: $(& $L.Python --version 2>&1)" } else { Add 'python: virtual environment missing' }
Add "node: $(if (Get-Command node -ErrorAction SilentlyContinue) { & node --version } else { 'not found (only needed to rebuild the web pages)' })"

Section 'configuration (secret values hidden)'
if ($cfg.Count -eq 0) { Add "no config at $($L.EnvFile)" }
foreach ($k in ($cfg.Keys | Sort-Object)) { Add ("{0}={1}" -f $k, $(if ($k -match '(?i)SECRET|PASSWORD|TOKEN|KEY') { '[REDACTED]' } else { $cfg[$k] })) }
$p = if ($Port) { $Port } elseif ($cfg['RINAAZ_PORT']) { [int]$cfg['RINAAZ_PORT'] } else { 8000 }

Section 'server'
$sp = Get-ServerPid $L.PidFile
Add "pid file: $(if ($sp) { "process $sp running" } elseif (Test-Path -LiteralPath $L.PidFile) { 'stale pid file' } else { 'none' })"
try { Add ("health: " + (Invoke-RestMethod -Uri "http://127.0.0.1:$p/api/health" -TimeoutSec 3 | ConvertTo-Json -Compress)) } catch { Add "health: no answer on port $p ($($_.Exception.Message))" }
$lst = Get-Listener $p
Add "listener: $(if ($lst) { "$($lst.LocalAddress):$($lst.LocalPort) (pid $($lst.OwningProcess))" } else { "nothing listening on port $p" })"
Add "lan addresses: $((@(Get-LanAddresses)) -join ', ')"

Section 'installation check (cli doctor)'
if ((Test-Path -LiteralPath $L.Python) -and (Test-Path -LiteralPath $L.Backend)) { (Invoke-RinaazCli $L @('doctor')).Out -split "`n" | ForEach-Object { Add $_ } } else { Add 'skipped: not installed' }

Section 'scheduled tasks'
foreach ($t in $TaskName, $BackupTaskName) {
    $st = Get-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue
    if (-not $st) { Add "'$t': not installed"; continue }
    $i = Get-ScheduledTaskInfo -TaskName $t -ErrorAction SilentlyContinue
    Add "'$t': state $($st.State), last run $($i.LastRunTime), last result $($i.LastTaskResult), next run $($i.NextRunTime), restart count $($st.Settings.RestartCount)"
}

Section 'firewall'
$fw = Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue
if ($fw) { $pf = $fw | Get-NetFirewallPortFilter; $af = $fw | Get-NetFirewallAddressFilter; Add "'$RuleName': enabled $($fw.Enabled), profile $($fw.Profile), action $($fw.Action), port $($pf.LocalPort), remote $($af.RemoteAddress)" } else { Add "'$RuleName': not present" }
foreach ($n in @(Get-NetConnectionProfile -ErrorAction SilentlyContinue)) { Add "network '$($n.Name)': $($n.NetworkCategory)" }

Section 'backups'
if (Test-Path -LiteralPath $L.EnvFile) { (Invoke-RinaazCli $L @('list-backups')).Out -split "`n" | Select-Object -First 8 | ForEach-Object { Add $_ } }

Section 'disk space'
foreach ($d in (Get-PSDrive -PSProvider FileSystem | Where-Object { $null -ne $_.Free })) { Add ("{0}: {1:N1} GB free of {2:N1} GB" -f $d.Name, ($d.Free / 1GB), (($d.Free + $d.Used) / 1GB)) }

Section 'last 100 lines of logs\server.log'
if (Test-Path -LiteralPath $L.Log) { Get-Content -LiteralPath $L.Log -Tail 100 | ForEach-Object { Add $_ } } else { Add 'no server log' }

New-Item -ItemType Directory -Force -Path $L.logs | Out-Null
$report = Join-Path $L.logs ("diagnose-{0:yyyyMMdd-HHmmss}.txt" -f (Get-Date))
[IO.File]::WriteAllLines($report, $out, (New-Object Text.UTF8Encoding $false))
$out | ForEach-Object { Write-Host $_ }
Write-Step ok "report saved as $report - send this file to your maintainer (secret values are hidden)."
exit 0
