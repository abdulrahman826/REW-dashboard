# The "Update RINAAZ" icon: downloads the newest version from GitHub and installs it with that version's own update.ps1
# (backup first; the previous version is put back when the new one does not start). -MakeIcon puts the icon on the desktop.
param([string]$HomeDir, [switch]$MakeIcon, [switch]$Yes, [string]$Desktop = [Environment]::GetFolderPath('Desktop'))
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
$repo = 'abdulrahman826/REW-dashboard'
$L = Get-RinaazLayout (Get-RinaazHome $HomeDir)
$tmp = Join-Path $env:TEMP ('rinaaz-new-' + [guid]::NewGuid().ToString('N').Substring(0, 8))

function Wait-Reader { if (-not $Yes) { [void](Read-Host "`nPress Enter to close this window") } }

if (-not (Test-Path -LiteralPath $L.EnvFile)) { Write-Step FAIL "RINAAZ is not installed at $($L.Home); run install.ps1 first."; Wait-Reader; exit 1 }

if ($MakeIcon) {
    Sync-Ops $L                                 # the icon runs the installed copy, not this folder
    $lnk = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $Desktop 'Update RINAAZ.lnk'))
    $lnk.TargetPath = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
    $lnk.Arguments = '-NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $L.Ops 'update-online.ps1') + '" -HomeDir "' + $L.Home + '"'
    $lnk.WorkingDirectory = $L.Home
    $lnk.IconLocation = "$env:SystemRoot\System32\shell32.dll,238"
    $lnk.Description = 'Downloads and installs the newest version of RINAAZ'
    $lnk.Save()
    Write-Step ok "icon created: $(Join-Path $Desktop 'Update RINAAZ.lnk')"
    exit 0
}

$code = 1
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $ProgressPreference = 'SilentlyContinue'    # the progress bar makes downloads many times slower
    $verFile = Join-Path $L.app 'VERSION'
    $have = if (Test-Path -LiteralPath $verFile) { (Get-Content -LiteralPath $verFile -TotalCount 1).Trim() } else { 'unknown' }
    Write-Step info 'looking for a newer version ...'
    $sha = ''
    try { $sha = [string](Invoke-RestMethod -Uri "https://api.github.com/repos/$repo/commits/HEAD" -UseBasicParsing -TimeoutSec 30).sha } catch { }
    if ($sha -notmatch '^[0-9a-f]{40}$') { throw 'GitHub could not be reached. Check the internet connection and try again. Nothing was changed.' }
    $new = $sha.Substring(0, 7)
    if ($have -eq $new) { Write-Step ok "RINAAZ is already the newest version ($have)."; $code = 0; return }

    Write-Host "`nA new version is available ($have -> $new)."
    Write-Host "Save your work in RINAAZ first. Updating takes a few minutes, and RINAAZ is closed for part of it.`n"
    if (-not $Yes -and (Read-Host 'Type Y and press Enter to update, or just Enter to cancel') -notmatch '^\s*y') { Write-Step skip 'cancelled; nothing was changed.'; $code = 0; return }

    New-Item -ItemType Directory -Path $tmp | Out-Null
    $zip = Join-Path $tmp 'r.zip'
    try { Invoke-WebRequest -Uri "https://github.com/$repo/archive/$sha.zip" -OutFile $zip -UseBasicParsing -TimeoutSec 300 }
    catch { throw 'the download failed. Check the internet connection and try again. Nothing was changed.' }
    Expand-Archive -LiteralPath $zip -DestinationPath $tmp
    $src = Get-ChildItem -LiteralPath $tmp -Directory | Select-Object -First 1
    $upd = Join-Path $src.FullName 'ops\windows\update.ps1'
    if (-not (Test-Path -LiteralPath $upd)) { throw 'the download is not complete. Nothing was changed.' }
    Write-Step ok "version $new downloaded"

    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $upd -HomeDir $L.Home
    $code = $LASTEXITCODE
    if ($code -eq 0) {
        [IO.File]::WriteAllText($verFile, "$new`r`n")       # a download is not a git checkout, so update.ps1 can only write a date
        Write-Host ''
        Write-Step ok "RINAAZ is now version $new. Refresh its page (F5) before you go on."
    } else { Write-Step FAIL 'the update was not installed. Send a photo of this window to whoever looks after RINAAZ.' }
} catch { Write-Step FAIL $_.Exception.Message }
finally {
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
    Wait-Reader
    exit $code
}
