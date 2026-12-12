# Prints what the planned JARVIS voice assistant needs to know about a PC. Stands alone: send just this file.
# Read-only: no administrator rights, no changes, no network, no recording, and it never looks at RINAAZ data or
# settings. It prints no user name, computer name or serial number. Windows PowerShell 5.1 compatible.
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\check-workshop-pc.ps1
$ErrorActionPreference = 'Stop'

function Show-Section {
    param([Parameter(Mandatory)][string]$Title, [Parameter(Mandatory)][scriptblock]$Body)
    Write-Output ''
    Write-Output "[$Title]"
    try { $lines = @(& $Body) } catch { $lines = @("could not be read: $($_.Exception.Message)") }
    if ($lines.Count -eq 0) { $lines = @('none found') }
    foreach ($l in $lines) { Write-Output "  $l" }
}

function Get-ToolVersion {
    param([Parameter(Mandatory)][string]$Name, [string[]]$Arguments = @('--version'))
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) { return $null }
    $ErrorActionPreference = 'Continue'
    try { $out = [string](& $Name @Arguments 2>$null | Select-Object -First 1) } catch { return $null }
    if ($out -match '\d+\.\d+') { return $out.Trim() }       # the Windows "python" Store stub prints no version
    return $null
}

Write-Output '===== RINAAZ workshop PC report (copy everything down to END) ====='
Write-Output "Date: $(Get-Date -Format 'yyyy-MM-dd HH:mm')"

Show-Section 'Windows' {
    $os = Get-CimInstance Win32_OperatingSystem
    "$($os.Caption.Trim()) | version $($os.Version) | build $($os.BuildNumber)"
    "Architecture: $($os.OSArchitecture)"
    $cs = Get-CimInstance Win32_ComputerSystem
    "Model: $($cs.Manufacturer) $($cs.Model)"
    if (@(Get-CimInstance Win32_Battery).Count) { 'Type: laptop (has a battery)' } else { 'Type: desktop (no battery seen)' }
}

Show-Section 'Processor' {
    foreach ($c in Get-CimInstance Win32_Processor) {
        "$($c.Name.Trim()) | $($c.NumberOfCores) cores, $($c.NumberOfLogicalProcessors) threads"
    }
}

Show-Section 'Memory' {
    $total = (Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB
    $free = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB
    'Installed: {0:N1} GB | free right now: {1:N1} GB' -f $total, $free
}

Show-Section 'Graphics' {
    # Win32_VideoController.AdapterRAM stops at 4 GB, so the driver's own figure is read from the registry.
    $vram = @{}
    $class = 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
    foreach ($key in Get-ChildItem $class -ErrorAction SilentlyContinue) {
        $p = Get-ItemProperty $key.PSPath -ErrorAction SilentlyContinue
        if ($p.DriverDesc -and $p.'HardwareInformation.qwMemorySize') { $vram[$p.DriverDesc] = [uint64]$p.'HardwareInformation.qwMemorySize' }
    }
    foreach ($g in Get-CimInstance Win32_VideoController) {
        $size = if ($vram.ContainsKey($g.Name)) { '{0:N1} GB video memory' -f ($vram[$g.Name] / 1GB) } else { 'shared or not reported' }
        "$($g.Name) | $size | driver $($g.DriverVersion)"
    }
}

Show-Section 'Disk' {
    $d = Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$env:SystemDrive'"
    'System drive {0} {1:N0} GB free of {2:N0} GB' -f $env:SystemDrive, ($d.FreeSpace / 1GB), ($d.Size / 1GB)
    try { foreach ($p in Get-PhysicalDisk) { "Physical disk: $($p.MediaType), {0:N0} GB" -f ($p.Size / 1GB) } }
    catch { 'Disk type (SSD or HDD): not available without administrator rights' }
}

Show-Section 'Software' {
    $python = Get-ToolVersion 'py' @('-3', '--version')
    if (-not $python) { $python = Get-ToolVersion 'python' }
    if ($python) { "Python: $python" } else { 'Python: not found' }
    $node = Get-ToolVersion 'node'
    if ($node) { "Node.js: $node" } else { 'Node.js: not found' }
}

Show-Section 'Microphones (listed only, nothing is recorded)' {
    # capture endpoints carry {0.0.1.…} in their id; speakers carry {0.0.0.…}
    Get-PnpDevice -Class AudioEndpoint -PresentOnly |
        Where-Object { $_.InstanceId -like '*{0.0.1.*' } |
        ForEach-Object { "$($_.FriendlyName) | $($_.Status)" }
}

Show-Section 'Windows speech voices (for spoken replies later)' {
    Get-ChildItem 'HKLM:\SOFTWARE\Microsoft\Speech_OneCore\Voices\Tokens' -ErrorAction SilentlyContinue |
        ForEach-Object { $_.PSChildName }
}

Write-Output ''
Write-Output '===== END ====='
