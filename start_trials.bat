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
"%PY%" -c "import sys, frida, tkinter; assert sys.version_info[:2] == (3, 13); assert frida.__version__ == '16.5.9'" >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python, Tkinter, or Frida is unavailable. Run setup.bat.
  pause
  exit /b 1
)
echo ============================================================
echo   Google AI Pro - Trial Manager
echo ============================================================
echo Opening the offer manager. All scanned offers start selected.
echo Select offers and click Start registration. Confirm manually in Google Play.
echo.
"%PY%" "trial_manager.py"
set "RESULT=%ERRORLEVEL%"
echo.
pause
exit /b %RESULT%
