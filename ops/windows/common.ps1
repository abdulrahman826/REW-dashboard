# Shared helpers for the RINAAZ Windows scripts. Dot-source it: . "$PSScriptRoot\common.ps1"
# Windows PowerShell 5.1 compatible. Never prints or logs secrets.

function Write-Step {
    param([Parameter(Mandatory)][ValidateSet('ok', 'skip', 'FAIL', 'info', 'WARN')][string]$Level, [Parameter(Mandatory)][string]$Text)
    Write-Host "[$Level] $Text"
}

function Get-RinaazHome {
    param([string]$HomeDir)
    if ($HomeDir) { $h = $HomeDir }
    elseif ($env:RINAAZ_HOME) { $h = $env:RINAAZ_HOME }
    else { $h = Join-Path $env:LOCALAPPDATA 'rew-dashboard' }
    $full = [IO.Path]::GetFullPath($h)
    if ($full.Length -gt 3) { $full = $full.TrimEnd('\') }     # a trailing backslash would break quoted arguments
    return $full
}

function Get-RinaazLayout {
    param([Parameter(Mandatory)][string]$RootDir)
    $d = @{ Home = $RootDir }
    foreach ($n in 'app', 'venv', 'data', 'backups', 'logs', 'config', 'run') { $d[$n] = Join-Path $RootDir $n }
    $d.Ops = Join-Path $RootDir 'ops'           # copy of ops\windows that the scheduled tasks run (the repository may move)
    $d.Python = Join-Path $RootDir 'venv\Scripts\python.exe'
    $d.Backend = Join-Path $RootDir 'app\backend'
    $d.Dist = Join-Path $RootDir 'app\frontend\dist'
    $d.EnvFile = Join-Path $RootDir 'config\rinaaz.env'
    $d.PidFile = Join-Path $RootDir 'run\server.pid'
    $d.Log = Join-Path $RootDir 'logs\server.log'
    $d.Db = Join-Path $RootDir 'data\rinaaz.db'
    $d.Repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
    return $d
}

# Quote arguments for a child process command line (Windows rules: double the backslashes before a quote and at the
# end of an argument), so a path such as 'C:\My Folder\' survives.
function ConvertTo-ArgText {
    param([string[]]$Arguments)
    return (($Arguments | ForEach-Object {
        $a = $_ -replace '(\\*)"', '$1$1\"'
        $a = $a -replace '(\\+)$', '$1$1'
        '"' + $a + '"'
    }) -join ' ')
}

# Copy ops\windows (without the drills) to <home>\ops, so the scheduled tasks do not depend on where the repository is.
function Sync-Ops {
    param([Parameter(Mandatory)]$Layout)
    $src = [IO.Path]::GetFullPath($PSScriptRoot).TrimEnd('\')
    if ($src -ieq $Layout.Ops.TrimEnd('\')) { return }          # already running from the copy
    New-Item -ItemType Directory -Force -Path $Layout.Ops | Out-Null
    & robocopy.exe $src $Layout.Ops /MIR /XD drills /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy of the ops scripts failed ($LASTEXITCODE)" }
    Write-Step ok "scripts copied to $($Layout.Ops) (the scheduled tasks run these)"
}

function Read-EnvFile {
    param([Parameter(Mandatory)][string]$Path)
    $v = @{}
    if (-not (Test-Path -LiteralPath $Path)) { return $v }
    foreach ($line in [IO.File]::ReadAllLines($Path)) {
        $t = $line.Trim()
        if (-not $t -or $t.StartsWith('#')) { continue }
        $i = $t.IndexOf('=')
        if ($i -lt 1) { continue }
        $val = $t.Substring($i + 1).Trim()
        if ($val.Length -ge 2 -and ($val[0] -eq '"' -or $val[0] -eq "'") -and $val[$val.Length - 1] -eq $val[0]) { $val = $val.Substring(1, $val.Length - 2) }
        $v[$t.Substring(0, $i).Trim()] = $val
    }
    return $v
}

function Test-Admin {
    $p = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    return $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

# Run a script block with extra environment variables, restoring the caller's environment afterwards.
function Invoke-WithEnv {
    param([Parameter(Mandatory)][hashtable]$Env, [Parameter(Mandatory)][scriptblock]$Script)
    $old = @{}
    foreach ($k in $Env.Keys) { $old[$k] = [Environment]::GetEnvironmentVariable($k); [Environment]::SetEnvironmentVariable($k, [string]$Env[$k]) }
    try { & $Script } finally { foreach ($k in $old.Keys) { [Environment]::SetEnvironmentVariable($k, $old[$k]) } }
}

# Run a native program; returns its exit code. Output goes to the console (stderr is not turned into errors).
function Invoke-Native {
    param([Parameter(Mandatory)][string]$Exe, [string[]]$Arguments = @())
    $ErrorActionPreference = 'Continue'
    & $Exe @Arguments | ForEach-Object { Write-Host "$_" }
    return $LASTEXITCODE
}

function Find-Python {
    $cands = @()
    if (Get-Command py -ErrorAction SilentlyContinue) { $cands += , @('py', '-3.12') }
    if (Get-Command python -ErrorAction SilentlyContinue) { $cands += , @('python') }
    $code = "import sys; print(sys.executable if sys.version_info >= (3, 12) else '')"
    foreach ($c in $cands) {
        try {
            $ErrorActionPreference = 'Continue'
            if ($c.Count -gt 1) { $out = & $c[0] $c[1] -c $code 2>$null } else { $out = & $c[0] -c $code 2>$null }
            if ($out -and (Test-Path -LiteralPath ([string]$out).Trim())) { return ([string]$out).Trim() }
        } catch { }
    }
    return $null
}

function Test-ServerPid {
    param([int]$ProcessId)
    $p = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    return [bool]($p -and $p.ProcessName -like 'python*')
}

# The pid in the pid file when that process is alive, else $null.
function Get-ServerPid {
    param([Parameter(Mandatory)][string]$PidFile)
    if (-not (Test-Path -LiteralPath $PidFile)) { return $null }
    $t = Get-Content -LiteralPath $PidFile -Raw -ErrorAction SilentlyContinue
    $n = 0
    if ($t -and [int]::TryParse($t.Trim(), [ref]$n) -and (Test-ServerPid $n)) { return $n }
    return $null
}

function Get-Listener {
    param([int]$Port)
    return Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue | Select-Object -First 1
}

# IPv4 addresses of adapters whose network profile is Private or Domain.
function Get-LanAddresses {
    $out = @()
    try {
        $ok = @(Get-NetConnectionProfile -ErrorAction Stop | Where-Object { $_.NetworkCategory -in 'Private', 'DomainAuthenticated' } | ForEach-Object { $_.InterfaceIndex })
        foreach ($a in Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop) {
            if ($ok -contains $a.InterfaceIndex -and $a.IPAddress -notlike '127.*' -and $a.IPAddress -notlike '169.254.*') { $out += $a.IPAddress }
        }
    } catch { }
    return $out
}

# Poll the health URL; returns the parsed response or $null on timeout (or when $Process exits first).
function Wait-Health {
    param([Parameter(Mandatory)][string]$Url, [int]$TimeoutSec = 30, $Process = $null)
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        try {
            $r = Invoke-RestMethod -Uri $Url -TimeoutSec 2
            if ($r.status -eq 'ok') { return $r }
        } catch { }
        if ($Process -and $Process.HasExited) { return $null }
        Start-Sleep -Milliseconds 500
    }
    return $null
}

# Restrict a file to the current user and SYSTEM (no inheritance).
function Protect-File {
    param([Parameter(Mandatory)][string]$Path)
    $me = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    & icacls.exe $Path /inheritance:r /grant:r "*${me}:(F)" "*S-1-5-18:(F)" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "icacls failed on $Path" }
}

# Ask a console process (by pid) to stop like Ctrl+Break. Done from a throw-away hidden PowerShell,
# because attaching to another console would detach this one.
function Send-CtrlBreak {
    param([Parameter(Mandatory)][int]$ProcessId)
    $code = @"
Add-Type -Namespace W -Name K -MemberDefinition '[DllImport("kernel32.dll")] public static extern bool FreeConsole(); [DllImport("kernel32.dll")] public static extern bool AttachConsole(uint p); [DllImport("kernel32.dll")] public static extern bool SetConsoleCtrlHandler(IntPtr h, bool a); [DllImport("kernel32.dll")] public static extern bool GenerateConsoleCtrlEvent(uint e, uint g);'
[void][W.K]::FreeConsole()
if (-not [W.K]::AttachConsole($ProcessId)) { exit 3 }
[void][W.K]::SetConsoleCtrlHandler([IntPtr]::Zero, `$true)
[void][W.K]::GenerateConsoleCtrlEvent(1, 0)
Start-Sleep -Milliseconds 500
"@
    $enc = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($code))
    $p = Start-Process powershell.exe -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $enc -WindowStyle Hidden -Wait -PassThru
    return ($p.ExitCode -eq 0)
}

function Get-FreePort {
    $t = New-Object Net.Sockets.TcpListener([Net.IPAddress]::Loopback, 0); $t.Start(); $p = $t.LocalEndpoint.Port; $t.Stop()
    return $p
}

# Run `python -m rinaaz.cli <args>` from the installed app with the installation's env file; captures stdout+stderr.
# Returns @{ Code = <exit code>; Out = <text> }. Nothing is echoed.
function Invoke-RinaazCli {
    param([Parameter(Mandatory)]$Layout, [Parameter(Mandatory)][string[]]$CliArgs)
    $psi = New-Object Diagnostics.ProcessStartInfo
    $psi.FileName = $Layout.Python
    $psi.Arguments = '-m rinaaz.cli ' + (ConvertTo-ArgText $CliArgs)
    $psi.WorkingDirectory = $Layout.Backend
    $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    $psi.EnvironmentVariables['RINAAZ_ENV_FILE'] = $Layout.EnvFile
    $psi.EnvironmentVariables['PYTHONUTF8'] = '1'
    $proc = [Diagnostics.Process]::Start($psi)
    $so = $proc.StandardOutput.ReadToEndAsync()
    $se = $proc.StandardError.ReadToEnd()
    $proc.WaitForExit()
    $text = (($so.Result + "`n" + $se) -split "`r?`n" | Where-Object { $_.Trim() }) -join "`n"
    return @{ Code = $proc.ExitCode; Out = $text }
}

# stop.ps1 leaves run\stopped.flag so the scheduled task does not revive a server that was stopped on purpose.
# A flag older than the last boot is stale (the PC was restarted since) and is ignored.
function Test-StoppedOnPurpose {
    param([Parameter(Mandatory)]$Layout)
    $f = Join-Path $Layout.run 'stopped.flag'
    if (-not (Test-Path -LiteralPath $f)) { return $false }
    $boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
    if ((Get-Item -LiteralPath $f).LastWriteTime -gt $boot) { return $true }
    Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue
    return $false
}
