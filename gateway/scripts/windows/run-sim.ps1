# SPDX-License-Identifier: MIT
# M17Link vehicle gateway: run the SIMULATOR on a Windows PC, to explore the web app before a Raspberry Pi install.
# No radio, no SDR, no RF, no Internet service and no Telegram credentials are used. The server listens on
# 127.0.0.1 only (this PC). Nothing is installed system-wide: a virtual environment is made in gateway\.venv-vgw of the
# repository root, and the simulator's data goes to %LOCALAPPDATA%\M17Link\vgw-sim.
#
#   powershell -ExecutionPolicy Bypass -File gateway\scripts\windows\run-sim.ps1            (opens the browser)
#   powershell -ExecutionPolicy Bypass -File gateway\scripts\windows\run-sim.ps1 -Port 8490 -NoBrowser
#   powershell -ExecutionPolicy Bypass -File gateway\scripts\windows\run-sim.ps1 -Check     (start, check, stop: CI)
#
# Needs Python 3.11 or newer (py launcher or python on PATH). Node.js 20+ is needed once, to build the web app;
# without it the API runs alone (http://127.0.0.1:<port>/docs).
param(
  [int]$Port = 8480,
  [switch]$NoBrowser,
  [switch]$Check,
  [switch]$Auth
)
$ErrorActionPreference = "Stop"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..")).Path
$Venv = Join-Path $Repo "gateway\.venv-vgw"
$Py = Join-Path $Venv "Scripts\python.exe"
$Data = Join-Path $env:LOCALAPPDATA "M17Link\vgw-sim"

function Say($m) { Write-Host "[m17link] $m" }

# 1. Python and the virtual environment
if (-not (Test-Path $Py)) {
  $base = $null
  foreach ($c in @("py -3.12", "py -3.11", "py -3", "python")) {
    $parts = $c -split ' '; $exe = $parts[0]; $pre = @($parts | Select-Object -Skip 1)
    if (Get-Command $exe -ErrorAction SilentlyContinue) {
      $v = ""
      try { $v = & $exe @pre -c "import sys; print(int(sys.version_info >= (3, 11)))" 2>$null } catch { }
      if ($v -eq "1") { $base = $c; break }
    }
  }
  if (-not $base) { throw "Python 3.11 or newer was not found. Install it from python.org (tick 'Add to PATH')." }
  Say "creating $Venv with $base"
  $parts = $base -split ' '; $exe = $parts[0]; $pre = @($parts | Select-Object -Skip 1)
  & $exe @pre -m venv $Venv
  if ($LASTEXITCODE -ne 0) { throw "python -m venv failed" }
}
& $Py -m pip install -q --disable-pip-version-check -r (Join-Path $Repo "gateway\vgw\requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "pip install failed (see above)" }

# 2. The web app (built once; the gateway serves gateway\frontend\dist)
$Front = Join-Path $Repo "gateway\frontend"
if (-not (Test-Path (Join-Path $Front "dist\index.html"))) {
  if (Get-Command npm -ErrorAction SilentlyContinue) {
    Say "building the web app (once)"
    Push-Location $Front
    try {
      npm ci --no-audit --no-fund
      if ($LASTEXITCODE -ne 0) { throw "npm ci failed" }
      npm run build
      if ($LASTEXITCODE -ne 0) { throw "npm run build failed" }
    } finally { Pop-Location }
  } else {
    Say "Node.js not found: the API runs without the web app (install Node.js 20 LTS and run this again)"
  }
}

# 3. The simulator
New-Item -ItemType Directory -Force -Path $Data | Out-Null
$env:PYTHONPATH = Join-Path $Repo "gateway\vgw"
$SimArgs = @("-m", "m17link_vgw", "sim", "--port", "$Port", "--data", $Data)
if ($Auth) { $SimArgs += "--auth" }
$Url = "http://127.0.0.1:$Port/"
if ($Check) {
  $log = Join-Path $Data "sim-check.log"
  $p = Start-Process -FilePath $Py -ArgumentList $SimArgs -PassThru -NoNewWindow -RedirectStandardOutput $log `
    -RedirectStandardError "$log.err"
  try {
    $ok = $false
    for ($i = 0; $i -lt 60 -and -not $ok; $i++) {
      Start-Sleep -Seconds 1
      try { $h = Invoke-RestMethod "${Url}api/v1/health" -TimeoutSec 2; $ok = [bool]$h.ok } catch { }
    }
    if (-not $ok) { Get-Content $log, "$log.err" -ErrorAction SilentlyContinue; throw "the simulator did not answer /api/v1/health" }
    $st = Invoke-RestMethod "${Url}api/v1/status" -TimeoutSec 5
    Say ("health ok; radio backend: {0}, state: {1}" -f $st.radio.backend, $st.radio.state)
    $web = Invoke-WebRequest $Url -UseBasicParsing -TimeoutSec 5
    Say ("web app: HTTP {0}" -f $web.StatusCode)
    Say "CHECK PASSED (SIMULATION on Windows)"
  } finally {
    Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
  }
  exit 0
}
Say "starting the SIMULATOR on $Url (Ctrl+C to stop)"
if (-not $NoBrowser) { Start-Job -ScriptBlock { param($u) Start-Sleep 4; Start-Process $u } -ArgumentList $Url | Out-Null }
& $Py @SimArgs
