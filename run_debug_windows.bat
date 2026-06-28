@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call run_windows.bat
".venv\Scripts\python.exe" main.py
pause
