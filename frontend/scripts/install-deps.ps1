# Installs node_modules OUTSIDE the OneDrive tree and (re)creates the junction frontend\node_modules.
# npm replaces a junction with a real folder, so never run `npm install` in frontend\ directly: run this script.
# Usage (from frontend\):  powershell -File scripts\install-deps.ps1 [npm install args, e.g. -D some-package@1.2.3]
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $PSScriptRoot
$store = Join-Path $env:USERPROFILE '.rew-build\frontend-node_modules'
New-Item -ItemType Directory -Force $store | Out-Null
Copy-Item "$here\package.json" $store -Force
if (Test-Path "$here\package-lock.json") { Copy-Item "$here\package-lock.json" $store -Force }
Push-Location $store
try { & npm install --no-audit --no-fund @args; if ($LASTEXITCODE) { throw "npm install failed" } } finally { Pop-Location }
Copy-Item "$store\package.json" $here -Force
Copy-Item "$store\package-lock.json" $here -Force
$link = Join-Path $here 'node_modules'
$item = Get-Item $link -ErrorAction SilentlyContinue
if ($item -and $item.LinkType -ne 'Junction') { throw "$link is a real folder; delete it first" }
if (-not $item) { cmd /c "mklink /J `"$link`" `"$store\node_modules`"" | Out-Null }
"node_modules -> $store\node_modules"
