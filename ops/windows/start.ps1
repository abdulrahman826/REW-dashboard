# Start the RINAAZ server (hidden background process by default; -Foreground keeps it in this console).
param([string]$HomeDir, [int]$Port, [switch]$Foreground, [switch]$Scheduled)   # -Scheduled: started by Task Scheduler; honours an intentional stop.ps1
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
$L = Get-RinaazLayout (Get-RinaazHome $HomeDir)
try {
    if (-not (Test-Path -LiteralPath $L.EnvFile) -or -not (Test-Path -LiteralPath $L.Python)) {
        Write-Step FAIL "not installed at $($L.Home); run install.ps1 first."; exit 1
    }
    if ($Scheduled -and (Test-StoppedOnPurpose $L)) { Write-Step skip 'the server was stopped on purpose (stop.ps1); run start.ps1 to start it again.'; exit 0 }
    Remove-Item -LiteralPath (Join-Path $L.run 'stopped.flag') -Force -ErrorAction SilentlyContinue
    $cfg = Read-EnvFile $L.EnvFile
    $p = if ($PSBoundParameters.ContainsKey('Port')) { $Port } elseif ($cfg['RINAAZ_PORT']) { [int]$cfg['RINAAZ_PORT'] } else { 8000 }
    $bind = if ($cfg['RINAAZ_HOST']) { $cfg['RINAAZ_HOST'] } else { '127.0.0.1' }
    $health = "http://127.0.0.1:$p/api/health"

    $running = Get-ServerPid $L.PidFile
    if ($running) {
        if (Wait-Health $health 3) { Write-Step skip "already running (pid $running) at http://127.0.0.1:$p/"; exit 0 }
        Write-Step FAIL "a server process (pid $running) exists but does not answer; run stop.ps1 first."; exit 1
    }
    if (Test-Path -LiteralPath $L.PidFile) { Remove-Item -LiteralPath $L.PidFile -Force; Write-Step ok 'removed a stale pid file' }
    $lst = Get-Listener $p
    if ($lst) {
        $o = Get-Process -Id $lst.OwningProcess -ErrorAction SilentlyContinue
        $who = if ($o) { "$($o.ProcessName) (pid $($o.Id))" } else { "pid $($lst.OwningProcess)" }
        Write-Step FAIL "port $p is already used by $who. Stop that program, or install with another port (install.ps1 -Port N)."; exit 1
    }

    New-Item -ItemType Directory -Force -Path $L.logs, $L.run | Out-Null
    $vars = @{ RINAAZ_ENV_FILE = $L.EnvFile; RINAAZ_PID_FILE = $L.PidFile; RINAAZ_PORT = [string]$p; PYTHONUNBUFFERED = '1'; PYTHONUTF8 = '1' }
    if ($Foreground) {
        Write-Step info "serving on port $p (Ctrl+C stops it)"
        if (-not $Scheduled) { Write-Step WARN 'closing this window stops RINAAZ. For everyday use run start.ps1 without -Foreground.' }
        Push-Location $L.Backend
        try {
            Invoke-WithEnv $vars { $ErrorActionPreference = 'Continue'; & $L.Python -m rinaaz.cli serve; $script:rc = $LASTEXITCODE }
        } finally { Pop-Location }
        exit $script:rc
    }

    # cmd.exe only supplies the "both streams into one log file" redirection; the pid file holds python's own pid.
    $cmdLine = '/d /c ""' + $L.Python + '" -m rinaaz.cli serve >> "' + $L.Log + '" 2>&1"'
    $proc = $null
    Invoke-WithEnv $vars {
        $script:proc = Start-Process -FilePath "$env:SystemRoot\System32\cmd.exe" -ArgumentList $cmdLine -WorkingDirectory $L.Backend -WindowStyle Hidden -PassThru
    }
    $r = Wait-Health $health 40 $proc
    if (-not $r) {
        Write-Step FAIL "the server did not become healthy. Last log lines ($($L.Log)):"
        if (Test-Path -LiteralPath $L.Log) { Get-Content -LiteralPath $L.Log -Tail 15 | ForEach-Object { Write-Host "    $_" } }
        $sp = Get-ServerPid $L.PidFile
        if ($sp) { Stop-Process -Id $sp -Force -ErrorAction SilentlyContinue }
        exit 1
    }
    Write-Step ok "server running (schema version $($r.schema_version)); pid $(Get-ServerPid $L.PidFile)"
    Write-Step ok "on this PC: http://127.0.0.1:$p/"
    Write-Step info 'you can close this window: RINAAZ keeps running.'
    $task = Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { $_.State -ne 'Disabled' -and "$($_.Actions.Arguments)" -like "*start.ps1*-HomeDir `"$($L.Home)`"*" }
    if (-not $task) { Write-Step WARN 'nothing starts RINAAZ again after a crash or a restart of the PC. Run task-install.ps1 once to turn that on.' }
    if ($bind -eq '0.0.0.0') {
        $ips = @(Get-LanAddresses)
        if ($ips.Count) { foreach ($ip in $ips) { Write-Step ok "on the shop network: http://${ip}:$p/" } }
        else { Write-Step WARN 'LAN mode is on but no Private/Domain network address was found; check the network profile.' }
    }
    exit 0
} catch { Write-Step FAIL "start: $($_.Exception.Message)"; exit 1 }
