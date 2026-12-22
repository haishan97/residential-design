@echo off
setlocal
cd /d "%~dp0"
set "PORT=%~1"
if "%PORT%"=="" set "PORT=8000"
set "VENV=%LOCALAPPDATA%\ResidentialDesign\venv-py311\Scripts\python.exe"

if not exist "%VENV%" (
  echo [Residential Design] First run: installing dependencies. Python 3.11 is required.
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\bootstrap.ps1"
  if errorlevel 1 (
    echo [Residential Design] Bootstrap failed. Please install Python 3.11 and retry.
    pause
    exit /b 1
  )
)

echo.
echo  Residential Design is starting (offline demo mode, no API key needed)
echo  Open: http://127.0.0.1:%PORT%/
echo  Press Ctrl+C to stop.
echo.

if not defined RD_NO_BROWSER (
  start "" powershell -NoProfile -WindowStyle Hidden -Command "for($i=0;$i -lt 40;$i++){ try { Invoke-RestMethod -Uri 'http://127.0.0.1:%PORT%/health' -TimeoutSec 2 | Out-Null; Start-Process 'http://127.0.0.1:%PORT%/'; break } catch { Start-Sleep -Milliseconds 500 } }"
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start.ps1" -Port %PORT% -Mock
endlocal
