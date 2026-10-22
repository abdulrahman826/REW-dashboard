# Stop, then start the RINAAZ server.
param([string]$HomeDir, [int]$Port)
$ErrorActionPreference = 'Stop'
$a = @{}
if ($HomeDir) { $a.HomeDir = $HomeDir }
& "$PSScriptRoot\stop.ps1" @a
if ($LASTEXITCODE -ne 0) { exit 1 }
if ($PSBoundParameters.ContainsKey('Port')) { $a.Port = $Port }
& "$PSScriptRoot\start.ps1" @a
exit $LASTEXITCODE
