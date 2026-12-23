# Update the installed program from this repository checkout: backup, keep the old program as app.previous\,
# build, stop, deploy, upgrade the database if needed (staged, `migrate --yes`), start, verify. If the new version does not come up healthy, the old program is put back.
# -SkipBuild keeps the web pages already installed: only for an update that changes nothing under frontend\.
param([string]$HomeDir, [int]$Port, [switch]$SkipBuild, [switch]$TestForceFailure)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
$L = Get-RinaazLayout (Get-RinaazHome $HomeDir)
$prev = Join-Path $L.Home 'app.previous'
$a = @{ HomeDir = $L.Home }
$startArgs = @{ HomeDir = $L.Home }
if ($Port) { $startArgs.Port = $Port }
function Copy-Tree([string]$From, [string]$To) {
    New-Item -ItemType Directory -Force -Path $To | Out-Null
    & robocopy.exe $From $To /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed ($LASTEXITCODE)" }
}
try {
    if (-not (Test-Path -LiteralPath $L.EnvFile) -or -not (Test-Path -LiteralPath $L.Python)) { Write-Step FAIL "not installed at $($L.Home); run install.ps1 first."; exit 1 }
    $cfg = Read-EnvFile $L.EnvFile
    $p = if ($Port) { $Port } elseif ($cfg['RINAAZ_PORT']) { [int]$cfg['RINAAZ_PORT'] } else { 8000 }
    $oldVer = if (Test-Path -LiteralPath (Join-Path $L.app 'VERSION')) { (Get-Content -LiteralPath (Join-Path $L.app 'VERSION') -TotalCount 1) } else { 'unknown' }
    Write-Step info "updating from version $oldVer"

    & "$PSScriptRoot\backup.ps1" @a
    if ($LASTEXITCODE -ne 0) { Write-Step FAIL 'the safety backup failed, so nothing was changed. Fix that first (see above).'; exit 1 }

    Copy-Tree $L.app $prev
    Write-Step ok "previous program kept at $prev"

    if (-not $SkipBuild) {
        & "$PSScriptRoot\build.ps1" @a
        if ($LASTEXITCODE -ne 0) { Write-Step FAIL 'building the web pages failed; the running program was not touched.'; exit 1 }
    }

    & "$PSScriptRoot\stop.ps1" @a
    if ($LASTEXITCODE -ne 0) { Write-Step FAIL 'could not stop the server; the program was not changed (new web pages may already be in place). Run update.ps1 again.'; exit 1 }

    $ok = $false
    $preMigration = ''
    & "$PSScriptRoot\deploy.ps1" @a
    if ($LASTEXITCODE -eq 0) {
        # The new program refuses an older database. The upgrade runs on a staged copy and replaces the live file only
        # after every check passed; if it fails the live database is untouched and the old program is put back below.
        $m = Invoke-RinaazCli $L @('migrate', '--yes')
        $m.Out -split "`n" | ForEach-Object { Write-Step info $_ }
        if ($m.Code -eq 0) {
            if ($m.Out -match 'pre-migration backup (\S+)') { $preMigration = $Matches[1] }
            & "$PSScriptRoot\start.ps1" @startArgs
            $ok = ($LASTEXITCODE -eq 0) -and [bool](Wait-Health "http://127.0.0.1:$p/api/health" 15) -and -not $TestForceFailure
            if ($TestForceFailure) { Write-Step WARN 'test hook: pretending the new version is unhealthy' }
        } else { Write-Step FAIL 'the database upgrade did not happen (the live database is untouched).' }
    }
    if ($ok) {
        $newVer = (Get-Content -LiteralPath (Join-Path $L.app 'VERSION') -TotalCount 1)
        Write-Step ok "updated $oldVer -> $newVer and the server is healthy. app.previous\ is kept until the next update."
        exit 0
    }

    Write-Step WARN 'the new version did not come up healthy: putting the previous program back'
    & "$PSScriptRoot\stop.ps1" @a | Out-Null
    Copy-Tree $prev $L.app
    if ($preMigration) {
        # the database was upgraded, and the previous program only reads the old schema: put the verified pre-upgrade copy back
        $r = Invoke-RinaazCli $L @('restore', $preMigration, '--yes')
        if ($r.Code -eq 0) { Write-Step ok "database restored to its state before the upgrade ($preMigration)" }
        else { Write-Step FAIL "could not put the pre-upgrade database back: $($r.Out). Run restore.ps1 -Name $preMigration" }
    }
    & "$PSScriptRoot\start.ps1" @startArgs
    if ($LASTEXITCODE -eq 0 -and (Wait-Health "http://127.0.0.1:$p/api/health" 15)) {
        Write-Step FAIL "update failed; version $oldVer is running again. Your data is unchanged except what the program wrote itself. Send the output of diagnose.ps1 to your maintainer."
    } else {
        Write-Step FAIL 'update failed AND the previous version did not start either. Run diagnose.ps1; the safety backup taken at the start is the newest file in the backups folder (restore.ps1 -Name <file>).'
    }
    exit 1
} catch { Write-Step FAIL "update: $($_.Exception.Message)"; exit 1 }
