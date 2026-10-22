# Show the state of the RINAAZ server. Exit code 0 only when it is running and healthy.
param([string]$HomeDir, [int]$Port)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
$L = Get-RinaazLayout (Get-RinaazHome $HomeDir)
try {
    if (-not (Test-Path -LiteralPath $L.EnvFile)) { Write-Step FAIL "not installed at $($L.Home); run install.ps1."; exit 1 }
    $cfg = Read-EnvFile $L.EnvFile
    $p = if ($PSBoundParameters.ContainsKey('Port')) { $Port } elseif ($cfg['RINAAZ_PORT']) { [int]$cfg['RINAAZ_PORT'] } else { 8000 }
    $healthy = $false

    $sp = Get-ServerPid $L.PidFile
    if ($sp) { Write-Step ok "process running (pid $sp)" } else { Write-Step FAIL 'process not running; run start.ps1' }

    $r = Wait-Health "http://127.0.0.1:$p/api/health" 3
    if ($r) { $healthy = [bool]$sp; Write-Step ok "health ok, schema version $($r.schema_version)" } else { Write-Step FAIL "no healthy answer on port $p" }

    $lst = Get-Listener $p
    if ($lst) { Write-Step ok "port $p listening on $($lst.LocalAddress)" } else { Write-Step FAIL "nothing is listening on port $p" }

    Write-Step info "this PC: http://127.0.0.1:$p/"
    if ($cfg['RINAAZ_HOST'] -eq '0.0.0.0') {
        $ips = @(Get-LanAddresses)
        if ($ips.Count) { foreach ($ip in $ips) { Write-Step info "shop network: http://${ip}:$p/" } } else { Write-Step WARN 'LAN mode but no Private/Domain network address found' }
    } else { Write-Step info 'loopback only (install.ps1 -Lan enables the shop network)' }

    if (Test-Path -LiteralPath $L.Db) { Write-Step info ("database {0:N1} MB at {1}" -f ((Get-Item -LiteralPath $L.Db).Length / 1MB), $L.Db) } else { Write-Step WARN 'database file not found' }
    $b = Get-ChildItem -LiteralPath $L.backups -Filter 'rinaaz-*.db' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($b) { Write-Step info ("newest backup {0}, {1:N0} hours old" -f $b.Name, ((Get-Date) - $b.LastWriteTime).TotalHours) } else { Write-Step WARN 'no backups yet' }
    foreach ($t in 'RINAAZ Server', 'RINAAZ Backup') {
        $st = Get-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue
        if ($st) { Write-Step info "scheduled task '$t': $($st.State)" } else { Write-Step info "scheduled task '$t': not installed" }
    }
    if ($healthy) { exit 0 } else { exit 1 }
} catch { Write-Step FAIL "status: $($_.Exception.Message)"; exit 1 }
