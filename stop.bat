@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" lifecycle.py
) else (
  python lifecycle.py
)
if errorlevel 1 pause
