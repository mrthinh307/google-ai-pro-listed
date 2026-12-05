@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
chcp 65001 >nul
cd /d "%~dp0"
title Project Setup
set "PY=%~dp0.venv\Scripts\python.exe"
if exist "%PY%" goto verify_python
if exist ".venv" (
  echo [ERROR] The existing .venv is incomplete. Rename it, then rerun setup.bat.
  goto failed
)
py -3.13 -c "import sys; assert sys.version_info[:2] == (3, 13)" >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Install Python 3.13 with the Python launcher, then rerun setup.bat.
  echo Download: https://www.python.org/downloads/windows/
  goto failed
)
py -3.13 -m venv ".venv"
if errorlevel 1 goto failed
:verify_python
"%PY%" -c "import sys; assert sys.version_info[:2] == (3, 13)" >nul 2>&1
if errorlevel 1 (
  echo [ERROR] The existing .venv cannot run Python 3.13.
  echo Keep Python 3.13 installed. If the project was moved, rename .venv and rerun setup.
  goto failed
)
"%PY%" -c "import tkinter; print('[OK] Tcl/Tk', tkinter.Tcl().eval('info patchlevel'))"
if errorlevel 1 (
  echo [ERROR] Modify your Python 3.13 installation and enable Tcl/Tk and IDLE.
  goto failed
)
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 goto failed
"%PY%" -m pip check
if errorlevel 1 goto failed
"%PY%" -c "import frida; assert frida.__version__ == '16.5.9'; print('[OK] Frida import verified.')"
if errorlevel 1 goto failed
if not exist "_plan_a_lib\modules\module_910.apk" (
  echo [ERROR] Missing _plan_a_lib\modules\module_910.apk. Download the complete project.
  goto failed
)
if not exist "ai_2028_only_skus.json" (
  echo [ERROR] Missing ai_2028_only_skus.json. Download the complete project.
  goto failed
)
"%PY%" -c "import pro_trials, subprocess; subprocess.run([pro_trials.adb_path(), 'version'], check=True, timeout=8, stdin=subprocess.DEVNULL)"
if errorlevel 1 (
  echo [ERROR] Install MuMu or add Android platform-tools to PATH, then rerun setup.
  goto failed
)
echo [OK] Setup complete. Start the emulator, then run start_trials.bat.
pause
exit /b 0
:failed
echo [ERROR] Setup did not complete. Fix the error above and rerun setup.bat.
pause
exit /b 1
