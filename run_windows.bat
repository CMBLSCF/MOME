@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creating virtual environment...
    py -3.11 -m venv .venv 2>nul || py -3 -m venv .venv
    if errorlevel 1 goto :error
)

echo [2/3] Installing or updating dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :error
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :error

echo [3/3] Starting WorkLog Agent...
start "WorkLog Agent" ".venv\Scripts\pythonw.exe" main.py
exit /b 0

:error
echo.
echo Startup failed. Check the messages above.
pause
exit /b 1
