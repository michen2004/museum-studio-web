@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
powershell.exe -NoProfile -Command "try { $null = Invoke-RestMethod -Uri 'http://127.0.0.1:8769/api/health' -TimeoutSec 4 -ErrorAction Stop; exit 0 } catch { exit 1 }"
if not errorlevel 1 (
  start "" "http://127.0.0.1:8769/"
  exit /b
)
set "P=%~dp0.venv\Scripts\python.exe"
if not exist "%P%" (
 echo Install the dependencies first. See README.md for setup instructions.
 echo   py -3.12 -m venv .venv
 echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
 pause
 exit /b 1
)
"%P%" -m studio serve --open
if errorlevel 1 pause
