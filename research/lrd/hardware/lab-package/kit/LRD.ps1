# SPDX-License-Identifier: MIT
# LRD laboratory kit launcher for Windows PowerShell 5.1 and later. It only finds Python and starts lrd_kit.py with your arguments:
#   .\LRD.ps1 verify
# No param() block: PowerShell would take the --options for itself. ASCII only: 5.1 reads a file without a BOM in the ANSI code page.
if ($PSVersionTable.PSVersion -lt [Version]'5.1') { Write-Host 'PowerShell 5.1 or later is needed.'; exit 2 }
$kit = Split-Path -Parent $MyInvocation.MyCommand.Path
$script = Join-Path $kit 'lrd_kit.py'

function Test-Python([string]$exe, [string[]]$pre) {
    # 5.1 turns a native program's stderr into errors: keep it inside Python
    $probe = 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'
    try { & $exe @pre -c $probe *> $null; return ($LASTEXITCODE -eq 0) } catch { return $false }
}

$python = $null; $pre = @()
$choices = @(@('py', '-3.12'), @('py', '-3'), @('python'))
if ($env:LRD_PYTHON) { $choices = @(, @($env:LRD_PYTHON)) }
foreach ($c in $choices) {
    if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { continue }
    $p = @(); if ($c.Count -gt 1) { $p = @($c[1]) }
    if (Test-Python $c[0] $p) { $python = $c[0]; $pre = $p; break }
}
if (-not $python) { Write-Host 'Python 3.9 or later was not found. Install Python from python.org, with the "py launcher".'; exit 2 }

# UTF-8 out of Python and into this window, for paths with Hebrew letters; put back afterwards
$old = [Console]::OutputEncoding
try {
    try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false } catch { }
    $a = @($args)
    & $python @pre -B -u -X utf8 $script @a
    $code = $LASTEXITCODE
} finally {
    try { [Console]::OutputEncoding = $old } catch { }
}
exit $code
