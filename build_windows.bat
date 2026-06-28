@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    py -3.11 -m venv .venv 2>nul || py -3 -m venv .venv
    if errorlevel 1 goto :error
)

".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt
if errorlevel 1 goto :error

rmdir /s /q build 2>nul
rmdir /s /q dist 2>nul

".venv\Scripts\pyinstaller.exe" --noconfirm --clean --windowed ^
  --name WorkLogAgent ^
  --collect-all keyring ^
  --collect-all imagehash ^
  main.py
if errorlevel 1 goto :error

echo.
echo Build completed: dist\WorkLogAgent\WorkLogAgent.exe
pause
exit /b 0

:error
echo.
echo Build failed.
pause
exit /b 1
