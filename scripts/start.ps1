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

# Semantic agent mode resolution:
#   -Mock                     -> offline deterministic mock adapter
#   .env absent / no API key  -> offline deterministic mock adapter (safe fallback)
#   .env external + API key   -> real external semantic agent
$envPath = Join-Path $projectRoot ".env"
$envText = if (Test-Path -LiteralPath $envPath) { Get-Content -LiteralPath $envPath -Raw -Encoding UTF8 } else { "" }
$mode = "external"
if ($envText -match '(?m)^\s*DESIGN_AGENT_MODE\s*=\s*"?([A-Za-z0-9_-]+)"?') {
    $mode = $Matches[1].ToLowerInvariant()
}
$hasKey = $false
if ($envText -match '(?m)^\s*DESIGN_SEMANTIC_AGENT_API_KEY\s*=\s*"?([^\r\n"]+)"?') {
    $keyValue = $Matches[1].Trim()
    $hasKey = $keyValue.Length -gt 0 -and $keyValue -notmatch '^(replace-me|your[-_]|placeholder|<)'
}

if ($Mock -or $mode -eq "mock" -or -not $hasKey) {
    $env:DESIGN_AGENT_MODE = "mock"
    if ($Mock) {
        Write-Host "[Residential Design] Semantic agent: offline mock mode (-Mock)."
    }
    elseif ($mode -eq "mock") {
        Write-Host "[Residential Design] Semantic agent: offline mock mode (.env DESIGN_AGENT_MODE=mock)."
    }
    else {
        Write-Host "[Residential Design] Semantic agent: offline mock mode (no DESIGN_SEMANTIC_AGENT_API_KEY in .env)."
    }
}
else {
    $env:DESIGN_AGENT_MODE = "external"
    Write-Host "[Residential Design] Semantic agent: external mode (.env credentials detected)."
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
