# Windows Firewall rule for LAN mode: inbound TCP on the server port, Private profile only, local subnet only.
# Needs an elevated PowerShell. -DryRun prints the exact rule and changes nothing (works without elevation).
# -Remove deletes the rule.
param([string]$HomeDir, [int]$Port, [switch]$Remove, [switch]$DryRun, [string]$RuleName = 'RINAAZ Dashboard (LAN)')
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
try {
    $L = Get-RinaazLayout (Get-RinaazHome $HomeDir)
    $cfg = Read-EnvFile $L.EnvFile
    $p = if ($Port) { $Port } elseif ($cfg['RINAAZ_PORT']) { [int]$cfg['RINAAZ_PORT'] } else { 8000 }
    $existing = Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue

    if ($Remove) {
        if (-not $existing) { Write-Step skip "firewall rule '$RuleName' does not exist"; exit 0 }
        if ($DryRun) { Write-Step info "dry run: would run Remove-NetFirewallRule -DisplayName '$RuleName'"; exit 0 }
        if (-not (Test-Admin)) { Write-Step FAIL 'removing the firewall rule needs Administrator rights. Open PowerShell with "Run as administrator" and run this again.'; exit 1 }
        Remove-NetFirewallRule -DisplayName $RuleName
        Write-Step ok "firewall rule '$RuleName' removed"
        exit 0
    }

    # Refuse on a Public network: the rule would not apply there anyway, and the PC should not be shared on it.
    $profiles = @(Get-NetConnectionProfile -ErrorAction SilentlyContinue)
    $private = @($profiles | Where-Object { $_.NetworkCategory -in 'Private', 'DomainAuthenticated' })
    $public = @($profiles | Where-Object { $_.NetworkCategory -eq 'Public' })
    $blocked = ($profiles.Count -gt 0 -and $private.Count -eq 0)
    foreach ($n in $profiles) { Write-Step info "network '$($n.Name)' (interface $($n.InterfaceIndex)) is $($n.NetworkCategory)" }
    if ($blocked) {
        Write-Step $(if ($DryRun) { 'WARN' } else { 'FAIL' }) ("the active network is Public, so " + $(if ($DryRun) { 'a real run would be refused' } else { 'no firewall rule was created' }) + ". If this really is your shop network, set it to Private: " +
            "Settings > Network & internet > Wi-Fi or Ethernet > your network > Network profile type = Private " +
            "(or in an Administrator PowerShell: Set-NetConnectionProfile -InterfaceIndex $($public[0].InterfaceIndex) -NetworkCategory Private). Then run this again.")
        if (-not $DryRun) { exit 1 }
    } elseif ($public.Count) { Write-Step WARN 'some other connected network is Public; the rule applies to the Private network only' }
    if ($cfg['RINAAZ_HOST'] -ne '0.0.0.0') { Write-Step WARN 'the server is in loopback-only mode (RINAAZ_HOST is not 0.0.0.0); run install.ps1 -Lan, then restart.ps1, or this rule has no use.' }

    $cmd = "New-NetFirewallRule -DisplayName '$RuleName' -Direction Inbound -Action Allow -Protocol TCP -LocalPort $p -Profile Private -RemoteAddress LocalSubnet"
    if ($DryRun) {
        Write-Step info "dry run: would run: $cmd"
        if ($existing) { Write-Step info "(the existing rule '$RuleName' would be replaced)" }
        Write-Step info 'creating it needs an elevated (Administrator) PowerShell'
        foreach ($ip in @(Get-LanAddresses)) { Write-Step info "devices on the shop network would use: http://${ip}:$p/" }
        Write-Step ok 'dry run only: nothing was changed'
        exit 0
    }
    if (-not (Test-Admin)) { Write-Step FAIL 'creating the firewall rule needs Administrator rights. Open PowerShell with "Run as administrator", go to this folder and run firewall.ps1 again. (-DryRun shows what it would do.)'; exit 1 }
    if ($existing) { Remove-NetFirewallRule -DisplayName $RuleName }
    [void](New-NetFirewallRule -DisplayName $RuleName -Direction Inbound -Action Allow -Protocol TCP -LocalPort $p -Profile Private -RemoteAddress LocalSubnet `
        -Description 'RINAAZ dashboard: shop network only. Never port-forward this.')
    Write-Step ok "firewall rule '$RuleName' created: TCP $p, Private networks, local subnet only"
    $ips = @(Get-LanAddresses)
    if ($ips.Count) { foreach ($ip in $ips) { Write-Step ok "devices on the shop network: http://${ip}:$p/" } } else { Write-Step WARN 'no Private/Domain network address was found; check the network profile.' }
    exit 0
} catch { Write-Step FAIL "firewall: $($_.Exception.Message)"; exit 1 }
