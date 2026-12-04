@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
chcp 65001 >nul
cd /d "%~dp0"
title Google AI Pro Trial Scanner
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo [ERROR] Local Python environment .venv was not found.
  echo         Run setup.bat first.
  pause & exit /b 1
)
"%PY%" -c "import sys, frida; assert sys.version_info[:2] == (3, 13); assert frida.__version__ == '16.5.9'" >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python or Frida is unavailable or incompatible. Run setup.bat.
  pause
  exit /b 1
)
echo Scan only. Checkout will not be opened.
echo.
echo --- Online devices ---
"%PY%" "pro_trials.py" --list-devices
echo.
set "SERIAL="
set /p "SERIAL=Serial: "
if "%SERIAL%"=="" ( echo. & echo [ERROR] A serial is required. & pause & exit /b 1 )
echo.
"%PY%" "pro_trials.py" --scan --serial "%SERIAL%"
set "RESULT=%ERRORLEVEL%"
echo.
pause
exit /b %RESULT%
