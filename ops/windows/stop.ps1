# Stop the RINAAZ server gracefully (Ctrl+Break through the pid file), forcing it after 10 seconds.
param([string]$HomeDir)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
$L = Get-RinaazLayout (Get-RinaazHome $HomeDir)
try {
    $sp = Get-ServerPid $L.PidFile
    if (-not $sp) {
        if (Test-Path -LiteralPath $L.PidFile) { Remove-Item -LiteralPath $L.PidFile -Force; Write-Step ok 'removed a stale pid file' }
        Write-Step skip 'the server is not running'
        exit 0
    }
    [void](Send-CtrlBreak $sp)
    $deadline = (Get-Date).AddSeconds(10)
    while ((Test-ServerPid $sp) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 250 }
    if (Test-ServerPid $sp) {
        Stop-Process -Id $sp -Force
        Start-Sleep -Milliseconds 500
        Write-Step WARN "the server did not stop within 10 seconds and was ended forcibly (pid $sp)"
    } else { Write-Step ok "server stopped gracefully (pid $sp)" }
    if (Test-Path -LiteralPath $L.PidFile) { Remove-Item -LiteralPath $L.PidFile -Force }
    exit 0
} catch { Write-Step FAIL "stop: $($_.Exception.Message)"; exit 1 }
