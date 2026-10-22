# LAN-mode drill: start with RINAAZ_HOST=0.0.0.0, assert the listener is on 0.0.0.0 and /api/health answers through this
# PC's own non-loopback IPv4; switch to loopback-only mode and assert that same LAN address is refused. The firewall rule
# is only dry-run here (creating it needs elevation); a second device is not available, so that check is SKIPPED.
param([string]$HomeDir = (Join-Path $env:TEMP ("rinaaz-drill-" + [guid]::NewGuid().ToString('N').Substring(0, 8))), [int]$Port = 0, [switch]$KeepHome)
$ErrorActionPreference = 'Stop'
$ops = Split-Path $PSScriptRoot -Parent
. "$ops\common.ps1"
if ($Port -eq 0) { $Port = Get-FreePort }
$L = Get-RinaazLayout $HomeDir
$script:failed = 0
$ruleName = 'RINAAZ-drill-rule-' + [guid]::NewGuid().ToString('N').Substring(0, 8)
$securePw = ConvertTo-SecureString ([guid]::NewGuid().ToString('N') + 'Aa1') -AsPlainText -Force

function Check([string]$Name, [bool]$Ok, [string]$Detail = '') { if ($Ok) { Write-Host "  PASS  $Name" } else { $script:failed++; Write-Host "  FAIL  $Name $Detail" } }
function Invoke-Ops([string]$Script, [hashtable]$Params) {
    $out = & "$ops\$Script" @Params *>&1 | Out-String
    $code = $LASTEXITCODE
    $out.TrimEnd().Split("`n") | ForEach-Object { Write-Host "    | $($_.TrimEnd())" }
    $script:lastOut = $out
    return $code
}
function Try-Get([string]$Url) {
    try { return Invoke-RestMethod -Uri $Url -TimeoutSec 4 } catch { return $null }
}

try {
    # This PC's own non-loopback, non-link-local IPv4 (prefer the adapter that has a default gateway).
    $gwIf = @(Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | Sort-Object RouteMetric | ForEach-Object { $_.InterfaceIndex })
    $cands = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' })
    $lanIp = $null
    foreach ($i in $gwIf) { $m = $cands | Where-Object { $_.InterfaceIndex -eq $i } | Select-Object -First 1; if ($m) { $lanIp = $m.IPAddress; break } }
    if (-not $lanIp -and $cands.Count) { $lanIp = $cands[0].IPAddress }
    Write-Host "LAN drill: home=$HomeDir port=$Port, this PC's LAN address = $lanIp"
    Check 'this PC has a non-loopback IPv4 address to test with' ([bool]$lanIp)
    if (-not $lanIp) { throw 'no LAN address' }

    Write-Host '== LAN mode'
    $rc = Invoke-Ops 'install.ps1' @{ HomeDir = $HomeDir; Port = $Port; Lan = $true; SkipBuild = $true; NoOwner = $true }
    Check 'install -Lan exits 0' ($rc -eq 0)
    Check 'config says RINAAZ_HOST=0.0.0.0' ((Read-EnvFile $L.EnvFile)['RINAAZ_HOST'] -eq '0.0.0.0')
    $rc = Invoke-Ops 'start.ps1' @{ HomeDir = $HomeDir }
    Check 'start exits 0' ($rc -eq 0)
    $lst = @(Get-NetTCPConnection -State Listen -LocalPort $Port)
    Check "listener is on 0.0.0.0 (found: $(($lst | ForEach-Object { $_.LocalAddress }) -join ','))" (@($lst | Where-Object { $_.LocalAddress -eq '0.0.0.0' }).Count -ge 1)
    $h = Try-Get "http://${lanIp}:$Port/api/health"
    Check "health answers through the LAN address http://${lanIp}:$Port" ($h -and $h.status -eq 'ok')
    $h = Try-Get "http://127.0.0.1:$Port/api/health"
    Check 'health answers on loopback too' ($h -and $h.status -eq 'ok')
    $lanUrls = @(Get-LanAddresses)
    Write-Host "    | start.ps1 LAN URL lines (Private/Domain networks only): $($lanUrls.Count) ($($lanUrls -join ', '))"

    Write-Host '== firewall.ps1 (dry run only; creating the rule needs elevation)'
    $rc = Invoke-Ops 'firewall.ps1' @{ HomeDir = $HomeDir; Port = $Port; DryRun = $true; RuleName = $ruleName }
    Check 'dry run exits 0 and creates nothing' ($rc -eq 0 -and -not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue))
    Check 'dry run prints the exact rule (TCP, port, Private, LocalSubnet)' ($script:lastOut -match "-Protocol TCP -LocalPort $Port -Profile Private -RemoteAddress LocalSubnet")
    if (-not (Test-Admin)) {
        $rc = Invoke-Ops 'firewall.ps1' @{ HomeDir = $HomeDir; Port = $Port; RuleName = $ruleName }
        Check 'real run without elevation (or on a Public network) is refused, no rule created' ($rc -eq 1 -and ($script:lastOut -match 'Administrator' -or $script:lastOut -match 'Public') -and -not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue))
        Write-Host '  SKIP  creating the real firewall rule (needs Administrator) - UNVERIFIED'
    } else { Write-Host '  SKIP  creating the firewall rule: refused to touch the real firewall from a drill' }
    Write-Host '  SKIP  connection from a second device on the shop network (no second device in this drill)'

    Write-Host '== loopback-only mode'
    $rc = Invoke-Ops 'stop.ps1' @{ HomeDir = $HomeDir }
    Check 'stop exits 0' ($rc -eq 0)
    $rc = Invoke-Ops 'install.ps1' @{ HomeDir = $HomeDir; Port = $Port; Lan = $false; SkipBuild = $true; NoOwner = $true }
    Check 'install -Lan:$false exits 0' ($rc -eq 0)
    Check 'config says RINAAZ_HOST=127.0.0.1' ((Read-EnvFile $L.EnvFile)['RINAAZ_HOST'] -eq '127.0.0.1')
    $rc = Invoke-Ops 'start.ps1' @{ HomeDir = $HomeDir }
    Check 'start exits 0' ($rc -eq 0)
    $lst = @(Get-NetTCPConnection -State Listen -LocalPort $Port)
    Check "listener is on 127.0.0.1 only (found: $(($lst | ForEach-Object { $_.LocalAddress }) -join ','))" ($lst.Count -ge 1 -and @($lst | Where-Object { $_.LocalAddress -ne '127.0.0.1' }).Count -eq 0)
    Check 'health answers on loopback' ([bool](Try-Get "http://127.0.0.1:$Port/api/health"))
    Check "the LAN address http://${lanIp}:$Port refuses the connection" (-not (Try-Get "http://${lanIp}:$Port/api/health"))
    $rc = Invoke-Ops 'stop.ps1' @{ HomeDir = $HomeDir }
    Check 'final stop exits 0' ($rc -eq 0)
} catch {
    $script:failed++
    Write-Host "  FAIL  drill aborted: $($_.Exception.Message)  at line $($_.InvocationInfo.ScriptLineNumber)"
} finally {
    Write-Host '== cleanup'
    try { & "$ops\stop.ps1" -HomeDir $HomeDir *>&1 | Out-Null } catch { }
    if (-not $KeepHome -and (Test-Path -LiteralPath $HomeDir)) { Remove-Item -LiteralPath $HomeDir -Recurse -Force -ErrorAction SilentlyContinue }
    Write-Host "  home exists: $(Test-Path -LiteralPath $HomeDir); listener on port: $([bool](Get-Listener $Port)); drill firewall rule exists: $([bool](Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue))"
}
if ($script:failed -eq 0) { Write-Host 'LAN DRILL: PASS (firewall rule creation and second-device checks SKIPPED)'; exit 0 } else { Write-Host "LAN DRILL: FAIL ($($script:failed) checks)"; exit 1 }
