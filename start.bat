@echo off
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.10 or newer is required and must be on PATH.
  pause
  exit /b 1
)

python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
  echo Python 3.10 or newer is required. Update Python, then run this launcher again.
  pause
  exit /b 1
)

python -c "import fastapi, uvicorn, multipart" >nul 2>nul
if errorlevel 1 (
  echo Installing the Dubbing Studio requirements...
  python -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Requirement installation failed.
    pause
    exit /b 1
  )
)

start "Turkish Dub Studio" /min python app.py --open-browser
