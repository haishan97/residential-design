param(
    [int]$Port = 8000,
    [switch]$Mock
)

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
    throw "Virtual environment not found. Run .\scripts\bootstrap.ps1 first."
}

if ($Mock) {
    $env:DESIGN_PROVIDER_MODE = "mock"
}

Push-Location $projectRoot
try {
    & $venvPython -m uvicorn residential_design.api:app `
        --app-dir src `
        --host 127.0.0.1 `
        --port $Port `
        --reload
}

finally {
    Pop-Location
}
