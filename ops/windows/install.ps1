# One-time (and safe to repeat) installation into %LOCALAPPDATA%\rew-dashboard (or -HomeDir).
# Re-running never regenerates the secret and never touches existing data.
param(
    [string]$HomeDir,
    [int]$Port = 8000,
    [switch]$Lan,
    [switch]$NoOwner,
    [switch]$SkipBuild,
    [string]$OwnerName,
    [System.Security.SecureString]$OwnerPassword     # for scripted installs/drills; otherwise asked for
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
$L = Get-RinaazLayout (Get-RinaazHome $HomeDir)

function Stop-Install([string]$Text) { Write-Step FAIL $Text; exit 1 }
function Invoke-Cli {
    param([string[]]$CliArgs, [string]$StdinText = $null)
    $vars = @{ RINAAZ_ENV_FILE = $L.EnvFile; PYTHONIOENCODING = 'utf-8'; PYTHONUTF8 = '1' }
    if ($null -ne $StdinText) {
        # .NET (and PowerShell's pipe) prepend a UTF-8 BOM to a child's stdin when the console code page is 65001.
        # utf-8-sig makes python drop it, so the password is stored exactly as typed.
        $vars.PYTHONIOENCODING = 'utf-8-sig'; $vars.Remove('PYTHONUTF8')
        $psi = New-Object Diagnostics.ProcessStartInfo
        $psi.FileName = $L.Python
        $psi.Arguments = '-m rinaaz.cli ' + (($CliArgs | ForEach-Object { '"' + ($_ -replace '"', '\"') + '"' }) -join ' ')
        $psi.WorkingDirectory = $L.Backend
        $psi.UseShellExecute = $false
        $psi.RedirectStandardInput = $true; $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
        $psi.CreateNoWindow = $true
        foreach ($k in $vars.Keys) { $psi.EnvironmentVariables[$k] = [string]$vars[$k] }
        $proc = [Diagnostics.Process]::Start($psi)
        $bytes = (New-Object Text.UTF8Encoding($false)).GetBytes($StdinText + "`n")
        $proc.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
        $proc.StandardInput.Close()
        $so = $proc.StandardOutput.ReadToEnd(); $se = $proc.StandardError.ReadToEnd()
        $proc.WaitForExit()
        foreach ($t in @($so, $se)) { if ($t) { $t.TrimStart([char]0xFEFF).TrimEnd().Split("`n") | ForEach-Object { Write-Host $_.TrimEnd() } } }
        return $proc.ExitCode
    }
    Push-Location $L.Backend          # the program is run from its folder (it is not pip-installed)
    try {
        Invoke-WithEnv $vars {
            $ErrorActionPreference = 'Continue'
            & $L.Python -m rinaaz.cli @CliArgs | ForEach-Object { Write-Host "$_" }
            $script:cliExit = $LASTEXITCODE
        }
    } finally { Pop-Location }
    return $script:cliExit
}

try {
    Write-Step info "installing into $($L.Home)"
    $py = Find-Python
    if (-not $py) { Stop-Install 'Python 3.12 or newer was not found. Install it from https://www.python.org/downloads/windows/ (tick "Add python.exe to PATH"), then run this again.' }
    Write-Step ok "Python found: $py"

    foreach ($n in 'app', 'data', 'backups', 'logs', 'config', 'run') { New-Item -ItemType Directory -Force -Path $L[$n] | Out-Null }
    Write-Step ok 'folders ready'

    if (Test-Path -LiteralPath $L.Python) { Write-Step skip 'virtual environment already exists' }
    else {
        if ((Invoke-Native $py @('-m', 'venv', $L.venv)) -ne 0) { Stop-Install 'could not create the virtual environment; see the messages above.' }
        Write-Step ok 'virtual environment created'
    }

    # web pages
    if ($SkipBuild -and (Test-Path -LiteralPath (Join-Path $L.Dist 'index.html'))) { Write-Step skip 'web pages already built' }
    elseif ($SkipBuild -and (Test-Path -LiteralPath (Join-Path $L.Repo 'frontend\dist\index.html'))) {
        New-Item -ItemType Directory -Force -Path $L.Dist | Out-Null
        & robocopy.exe (Join-Path $L.Repo 'frontend\dist') $L.Dist /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
        if ($LASTEXITCODE -ge 8) { Stop-Install 'could not copy the prebuilt web pages.' }
        Write-Step ok 'prebuilt web pages copied from frontend\dist'
    } else {
        & "$PSScriptRoot\build.ps1" -HomeDir $L.Home
        if ($LASTEXITCODE -ne 0) { Stop-Install 'building the web pages failed; fix the message above and run install.ps1 again.' }
    }

    & "$PSScriptRoot\deploy.ps1" -HomeDir $L.Home
    if ($LASTEXITCODE -ne 0) { Stop-Install 'deploying the program failed; fix the message above and run install.ps1 again.' }

    # configuration (secret generated once)
    $hostWanted = if ($Lan) { '0.0.0.0' } else { '127.0.0.1' }
    if (-not (Test-Path -LiteralPath $L.EnvFile)) {
        New-Item -ItemType File -Force -Path $L.EnvFile | Out-Null
        Protect-File $L.EnvFile                      # lock the file down BEFORE the secret is written to it
        $bytes = New-Object byte[] 32
        $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
        $rng.GetBytes($bytes)
        $rng.Dispose()
        $secret = -join ($bytes | ForEach-Object { $_.ToString('x2') })
        $lines = @(
            '# RINAAZ configuration. Contains a secret: do not share, copy or commit this file.',
            "RINAAZ_DB=sqlite:///$($L.Db -replace '\\', '/')",
            "RINAAZ_SECRET=$secret",
            'RINAAZ_SESSION_HOURS=12',
            "RINAAZ_BACKUP_DIR=$($L.backups)",
            "RINAAZ_LOG_DIR=$($L.logs)",
            "RINAAZ_FRONTEND_DIST=$($L.Dist)",
            "RINAAZ_HOST=$hostWanted",
            "RINAAZ_PORT=$Port"
        )
        [IO.File]::WriteAllText($L.EnvFile, (($lines -join "`r`n") + "`r`n"), (New-Object Text.UTF8Encoding $false))
        $secret = $null
        Write-Step ok 'configuration written (new secret generated, file readable by this user only)'
    } else {
        $cur = Read-EnvFile $L.EnvFile
        $text = [IO.File]::ReadAllText($L.EnvFile)
        $changed = $false
        if (($PSBoundParameters.ContainsKey('Lan')) -and $cur['RINAAZ_HOST'] -ne $hostWanted) {
            $text = $text -replace '(?m)^RINAAZ_HOST=.*$', "RINAAZ_HOST=$hostWanted"; $changed = $true
        }
        if ($PSBoundParameters.ContainsKey('Port') -and $cur['RINAAZ_PORT'] -ne [string]$Port) {
            $text = $text -replace '(?m)^RINAAZ_PORT=.*$', "RINAAZ_PORT=$Port"; $changed = $true
        }
        if ($changed) {
            [IO.File]::WriteAllText($L.EnvFile, $text, (New-Object Text.UTF8Encoding $false))
            Write-Step ok 'configuration updated (host/port); the secret was kept. Restart the server to apply.'
        } else { Write-Step skip 'configuration already exists (secret kept)' }
    }

    if ((Invoke-Cli @('init-db')) -ne 0) { Stop-Install 'database setup failed; see the message above.' }
    Write-Step ok 'database ready'

    # owner account
    if ($NoOwner) { Write-Step skip 'owner account not requested (-NoOwner)' }
    else {
        $probe = "import sqlite3,sys`nc = sqlite3.connect(sys.argv[1])`nprint(c.execute(`"select count(*) from users where role = 'owner'`").fetchone()[0])"
        $ErrorActionPreference = 'Continue'
        $owners = ($probe | & $L.Python - $L.Db 2>$null)
        $probeExit = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        if ($probeExit -ne 0) { Stop-Install 'could not read the user list from the database.' }
        if ([string]$owners -ne '0') { Write-Step skip 'an owner account already exists' }
        else {
            if (-not $OwnerName) { $OwnerName = (Read-Host 'Owner user name').Trim() }
            if (-not $OwnerName) { Stop-Install 'a user name is required.' }
            if (-not $OwnerPassword) {
                $p1 = Read-Host 'Owner password (at least 8 characters)' -AsSecureString
                $p2 = Read-Host 'Repeat the password' -AsSecureString
                $b1 = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($p1)
                $b2 = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($p2)
                $same = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b1) -ceq [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b2)
                [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b1); [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b2)
                if (-not $same) { Stop-Install 'the two passwords differ; run install.ps1 again.' }
                $OwnerPassword = $p1
            }
            $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($OwnerPassword)
            try {
                $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
                $rc = Invoke-Cli @('create-user', $OwnerName, 'owner', '--password-stdin') $plain
            } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr); $plain = $null }
            if ($rc -ne 0) { Stop-Install 'could not create the owner account; see the message above (password needs 8-128 characters).' }
            Write-Step ok "owner account '$OwnerName' created"
        }
    }

    $cfg = Read-EnvFile $L.EnvFile
    Write-Step ok "installed. URL on this PC: http://127.0.0.1:$($cfg['RINAAZ_PORT'])/"
    if ($cfg['RINAAZ_HOST'] -eq '0.0.0.0') {
        Write-Step info 'LAN mode: now run (as Administrator) ops\windows\firewall.ps1 so other devices on the shop network can connect.'
    }
    Write-Step info 'next: start.ps1 to run the server, status.ps1 to check it.'
    exit 0
} catch { Write-Step FAIL "install: $($_.Exception.Message)"; exit 1 }
