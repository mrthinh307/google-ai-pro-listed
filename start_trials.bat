@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
chcp 65001 >nul
cd /d "%~dp0"
title Google AI Pro Trial Checker
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo [ERROR] Local Python environment .venv was not found.
  echo Run setup.bat first.
  pause
  exit /b 1
)
"%PY%" -c "import sys, frida; assert sys.version_info[:2] == (3, 13); assert frida.__version__ == '16.5.9'" >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python or Frida is unavailable or incompatible. Run setup.bat.
  pause
  exit /b 1
)
echo ============================================================
echo   Google AI Pro - All Trial Offers
echo ============================================================
echo This tool lists trial offers and opens all of them in one checkout.
echo Review the actual price and renewal terms in Google Play.
echo.
echo --- Online devices ---
"%PY%" "pro_trials.py" --list-devices
if errorlevel 1 exit /b 1
set "SERIAL="
set /p "SERIAL=Device serial: "
if not defined SERIAL (
  echo [ERROR] A device serial is required.
  pause
  exit /b 1
)
"%PY%" "pro_trials.py" --serial "%SERIAL%" --all-offers
set "RESULT=%ERRORLEVEL%"
echo.
pause
exit /b %RESULT%
