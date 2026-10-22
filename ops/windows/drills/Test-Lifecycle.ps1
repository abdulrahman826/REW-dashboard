# Lifecycle drill: install -> start -> real API login + order -> stop -> start -> data persisted, plus ACL/secret checks.
# Uses a temporary home and a free port; removes everything at the end. Does not need elevation.
param([string]$HomeDir = (Join-Path $env:TEMP ("rinaaz-drill-" + [guid]::NewGuid().ToString('N').Substring(0, 8))), [int]$Port = 0, [switch]$KeepHome)
$ErrorActionPreference = 'Stop'
$ops = Split-Path $PSScriptRoot -Parent
. "$ops\common.ps1"

if ($Port -eq 0) {
    $t = New-Object Net.Sockets.TcpListener([Net.IPAddress]::Loopback, 0); $t.Start(); $Port = $t.LocalEndpoint.Port; $t.Stop()
}
$L = Get-RinaazLayout $HomeDir
$base = "http://127.0.0.1:$Port"
$script:failed = 0
$script:allOutput = New-Object Text.StringBuilder
$user = 'drillowner'
$chars = [char[]]'abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'
$rng = [Security.Cryptography.RandomNumberGenerator]::Create()
$b = New-Object byte[] 20; $rng.GetBytes($b); $rng.Dispose()
$plainPw = -join ($b | ForEach-Object { $chars[$_ % $chars.Length] })
$securePw = ConvertTo-SecureString $plainPw -AsPlainText -Force

function Check([string]$Name, [bool]$Ok, [string]$Detail = '') {
    if ($Ok) { Write-Host "  PASS  $Name" } else { $script:failed++; Write-Host "  FAIL  $Name $Detail" }
}
# Run a script in-process, capture everything it prints (so the output can be scanned for secrets) and echo it.
function Invoke-Ops([string]$Script, [hashtable]$Params) {
    $out = & "$ops\$Script" @Params *>&1 | Out-String
    $code = $LASTEXITCODE
    [void]$script:allOutput.Append($out)
    $out.TrimEnd().Split("`n") | ForEach-Object { Write-Host "    | $($_.TrimEnd())" }
    return $code
}
function Api([string]$Method, [string]$Path, $Body = $null, $Session = $null) {
    $p = @{ Uri = "$base$Path"; Method = $Method; ContentType = 'application/json'; TimeoutSec = 15 }
    if ($Body) { $p.Body = ($Body | ConvertTo-Json -Compress) }
    if ($Session) { $p.WebSession = $Session }
    return Invoke-RestMethod @p
}

try {
    Write-Host "Lifecycle drill: home=$HomeDir port=$Port"
    Write-Host '== install'
    $rc = Invoke-Ops 'install.ps1' @{ HomeDir = $HomeDir; Port = $Port; SkipBuild = $true; OwnerName = $user; OwnerPassword = $securePw }
    Check 'install exits 0' ($rc -eq 0) "(exit $rc)"
    Check 'env file exists' (Test-Path $L.EnvFile)
    $secret = (Read-EnvFile $L.EnvFile)['RINAAZ_SECRET']
    Check 'secret is 64 hex characters' ($secret -match '^[0-9a-f]{64}$')

    Write-Host '== env file ACL'
    $acl = Get-Acl $L.EnvFile
    $me = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $sids = @($acl.Access | ForEach-Object { $_.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value } | Sort-Object -Unique)
    $extra = @($sids | Where-Object { $_ -ne $me -and $_ -ne 'S-1-5-18' })
    Check 'inheritance removed' $acl.AreAccessRulesProtected
    Check 'only current user and SYSTEM have access' ($extra.Count -eq 0 -and $sids -contains $me) "(others: $($extra -join ','))"

    Write-Host '== start'
    $rc = Invoke-Ops 'start.ps1' @{ HomeDir = $HomeDir }
    Check 'start exits 0' ($rc -eq 0) "(exit $rc)"
    $h = Invoke-RestMethod "$base/api/health"
    Check 'health ok' ($h.status -eq 'ok')
    $rc = Invoke-Ops 'start.ps1' @{ HomeDir = $HomeDir }
    Check 'second start is refused/skipped without a second process' ($rc -eq 0 -and @(Get-NetTCPConnection -State Listen -LocalPort $Port).Count -eq 1)
    $rc = Invoke-Ops 'status.ps1' @{ HomeDir = $HomeDir }
    Check 'status exits 0 when healthy' ($rc -eq 0) "(exit $rc)"

    Write-Host '== login and create an order through the HTTP API'
    $s = $null
    $login = Invoke-RestMethod -Uri "$base/api/login" -Method Post -ContentType 'application/json' -Body (@{ username = $user; password = $plainPw } | ConvertTo-Json -Compress) -SessionVariable s
    Check 'login returns the owner' ($login.role -eq 'owner')
    $me2 = Api 'Get' '/api/me' $null $s
    Check 'session cookie works (/api/me)' ($me2.username -eq $user)
    $job = Api 'Post' '/api/jobs' @{ customer_name = 'Test Customer A'; order_date = '2026-10-21'; width_in = 12; height_in = 48; thickness_mm = 2; pieces = 2; weight_kg = 10; price_per_kg = 145; sheet_cost_per_kg = 70; scrap_per_kg = 33 } $s
    Check 'order created' ($job.id -gt 0)
    $orderNo = $job.order_no
    Write-Host "    order_no=$orderNo id=$($job.id)"

    Write-Host '== stop'
    $rc = Invoke-Ops 'stop.ps1' @{ HomeDir = $HomeDir }
    Check 'stop exits 0' ($rc -eq 0)
    Check 'port closed' (-not (Get-Listener $Port))
    Check 'pid file removed' (-not (Test-Path $L.PidFile))
    Check 'stopped gracefully (not forced)' ($script:allOutput.ToString() -match 'stopped gracefully')
    $rc = Invoke-Ops 'status.ps1' @{ HomeDir = $HomeDir }
    Check 'status exits non-zero when stopped' ($rc -ne 0)

    Write-Host '== start again: data must persist'
    $rc = Invoke-Ops 'start.ps1' @{ HomeDir = $HomeDir }
    Check 'start after stop exits 0' ($rc -eq 0)
    $s2 = $null
    [void](Invoke-RestMethod -Uri "$base/api/login" -Method Post -ContentType 'application/json' -Body (@{ username = $user; password = $plainPw } | ConvertTo-Json -Compress) -SessionVariable s2)
    $list = Api 'Get' '/api/jobs?limit=50' $null $s2
    $found = @($list.items | Where-Object { $_.id -eq $job.id -and $_.order_no -eq $orderNo })
    Check 'order persisted across stop/start' ($found.Count -eq 1)
    $rc = Invoke-Ops 'restart.ps1' @{ HomeDir = $HomeDir }
    Check 'restart.ps1 works' ($rc -eq 0 -and (Wait-Health "$base/api/health" 5))
    $rc = Invoke-Ops 'stop.ps1' @{ HomeDir = $HomeDir }
    Check 'final stop exits 0' ($rc -eq 0)

    Write-Host '== install a second time: must change nothing'
    $envHash = (Get-FileHash $L.EnvFile).Hash
    $dbHash = (Get-FileHash $L.Db).Hash
    $rc = Invoke-Ops 'install.ps1' @{ HomeDir = $HomeDir; Port = $Port; SkipBuild = $true; OwnerName = $user; OwnerPassword = $securePw }
    Check 'second install exits 0' ($rc -eq 0)
    Check 'env file (secret) unchanged' ((Get-FileHash $L.EnvFile).Hash -eq $envHash)
    Check 'database unchanged' ((Get-FileHash $L.Db).Hash -eq $dbHash)

    Write-Host '== the scheduled tasks run a copy of the scripts in <home>\ops (the repository may move)'
    Check 'install copied the scripts to <home>\ops, without the drills' ((Test-Path -LiteralPath (Join-Path $L.Ops 'start.ps1')) -and (Test-Path -LiteralPath (Join-Path $L.Ops 'backup.ps1')) -and -not (Test-Path -LiteralPath (Join-Path $L.Ops 'drills')))
    Remove-Item -LiteralPath (Join-Path $L.Ops 'status.ps1') -Force
    $rc = Invoke-Ops 'update.ps1' @{ HomeDir = $HomeDir; Port = $Port; SkipBuild = $true }
    Check 'update exits 0 and the server is healthy' ($rc -eq 0 -and (Invoke-RestMethod "$base/api/health").status -eq 'ok')
    Check 'update refreshed the copy in <home>\ops' (Test-Path -LiteralPath (Join-Path $L.Ops 'status.ps1'))
    $before = @(Get-ChildItem -LiteralPath $ops -File).Count
    $rc = Invoke-Ops 'build.ps1' @{ HomeDir = $HomeDir; BuildDir = (Split-Path $ops -Parent | Split-Path -Parent) }
    Check 'build.ps1 refuses a build folder that is the repository' ($rc -eq 1 -and $script:allOutput.ToString().Contains('refusing to build') -and @(Get-ChildItem -LiteralPath $ops -File).Count -eq $before)
    $rc = Invoke-Ops 'build.ps1' @{ HomeDir = $HomeDir; BuildDir = ([IO.Path]::GetPathRoot($ops)) }
    Check 'build.ps1 refuses a drive root' ($rc -eq 1)
    $psi = New-Object Diagnostics.ProcessStartInfo; $psi.FileName = $L.Python; $psi.UseShellExecute = $false; $psi.RedirectStandardOutput = $true
    $psi.Arguments = '-c "import sys; print(sys.argv[1])" ' + (ConvertTo-ArgText @('C:\a b\'))
    $pr = [Diagnostics.Process]::Start($psi); $q = $pr.StandardOutput.ReadToEnd().Trim(); $pr.WaitForExit()
    Check 'argument quoting keeps a trailing backslash' ($q -eq 'C:\a b\') "(got '$q')"

    $rc = Invoke-Ops 'stop.ps1' @{ HomeDir = $HomeDir }        # the running server keeps its log open
    Check 'stop after the update exits 0' ($rc -eq 0)

    Write-Host '== secret hygiene'
    $leaks = @()
    if ($script:allOutput.ToString().Contains($secret)) { $leaks += 'script output' }
    if ($script:allOutput.ToString().Contains($plainPw)) { $leaks += 'script output (password)' }
    foreach ($d in $L.logs, $L.run, $L.backups) {
        Get-ChildItem -LiteralPath $d -Recurse -File -ErrorAction SilentlyContinue | ForEach-Object {
            $txt = [Text.Encoding]::UTF8.GetString([IO.File]::ReadAllBytes($_.FullName))
            if ($txt.Contains($secret) -or $txt.Contains($plainPw)) { $leaks += $_.FullName }
        }
    }
    Check 'secret and password appear in no log file and no script output' ($leaks.Count -eq 0) "(in: $($leaks -join '; '))"
    $logFiles = @(Get-ChildItem -LiteralPath $L.logs -File -ErrorAction SilentlyContinue)
    Check 'a server log exists' ($logFiles.Count -ge 1)
} catch {
    $script:failed++
    Write-Host "  FAIL  drill aborted: $($_.Exception.Message)"
} finally {
    Write-Host '== cleanup'
    try { & "$ops\stop.ps1" -HomeDir $HomeDir *>&1 | Out-Null } catch { }
    if (-not $KeepHome -and (Test-Path -LiteralPath $HomeDir)) {
        Remove-Item -LiteralPath $HomeDir -Recurse -Force -ErrorAction SilentlyContinue
        Write-Host "  removed $HomeDir (exists: $(Test-Path -LiteralPath $HomeDir))"
    }
    $plainPw = $null
}
if ($script:failed -eq 0) { Write-Host 'LIFECYCLE DRILL: PASS'; exit 0 } else { Write-Host "LIFECYCLE DRILL: FAIL ($($script:failed) checks)"; exit 1 }
