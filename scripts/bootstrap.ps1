$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$venvRoot = if ($env:DESIGN_VENV_ROOT) {
    $env:DESIGN_VENV_ROOT
}
else {
    Join-Path $env:LOCALAPPDATA "ResidentialDesign\venv-py311"
}
$venvPython = Join-Path $venvRoot "Scripts\python.exe"

if (-not (Test-Path -LiteralPath $venvPython)) {
    $pythonCommand = Get-Command python -ErrorAction Stop
    $pythonVersion = & $pythonCommand.Source -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
    if ($pythonVersion -ne "3.11") {
        throw "Python 3.11 is required for bootstrap; current python is $pythonVersion."
    }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $venvRoot) | Out-Null
    # Keep the actual venv on an ASCII path; Anaconda venv creation fails in this
    # workspace's Chinese path on Windows.
    & $pythonCommand.Source -m venv $venvRoot
}

& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install "${projectRoot}[dev,cad]"

Write-Host "Bootstrap complete."
Write-Host "Run: .\scripts\start.ps1"
