@echo off
REM Transporter Desktop - Windows launcher.
REM Creates the app's own Python environment on first run, installs
REM dependencies, then opens the web UI. Free, no account needed.
setlocal
cd /d %~dp0

set PYLAUNCHER=py
where py >nul 2>nul
if errorlevel 1 (
  where python >nul 2>nul
  if errorlevel 1 (
    echo Python 3.10 or newer is needed. Install it from https://www.python.org/downloads/
    echo Tick "Add python.exe to PATH" during install, then run this file again.
    pause
    exit /b 1
  )
  set PYLAUNCHER=python
)

if not exist .venv (
  echo First run: creating the app environment, one time only...
  %PYLAUNCHER% -m venv .venv
  if errorlevel 1 (
    echo Could not create the Python environment.
    pause
    exit /b 1
  )
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip --quiet
pip install -r requirements.txt --quiet
if errorlevel 1 (
  echo Installing dependencies failed. Check the computer is online, then try again.
  pause
  exit /b 1
)

echo Starting Transporter Desktop...
echo First run: Windows Firewall may ask to allow Python. Click Allow,
echo Private networks. The iPhone app on the same Wi-Fi needs it.
python -m transporter
pause
