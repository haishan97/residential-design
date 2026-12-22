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

Push-Location $projectRoot
try {
    & $venvPython -m ruff check src tests
    if ($LASTEXITCODE -ne 0) { throw "ruff check failed." }
    & $venvPython -m pytest
}
finally {
    Pop-Location
}
