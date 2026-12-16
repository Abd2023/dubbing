@echo off
setlocal
cd /d "%~dp0"
where ffmpeg >nul 2>nul || set "PATH=%CD%\runtime\pyvideotrans\ffmpeg;%PATH%"
where ffmpeg >nul 2>nul || goto media
where ffprobe >nul 2>nul || goto media
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
  python -c "import sys; sys.exit(sys.version_info < (3, 11))" || goto missing
  python -m venv .venv || goto failed
)
"%PY%" -c "from pathlib import Path; import sys; p=Path('.venv/installed.txt'); sys.exit(not p.exists() or p.read_bytes()!=Path('requirements.txt').read_bytes())"
if errorlevel 1 (
  "%PY%" -m pip install -r requirements.txt || goto failed
  copy /y requirements.txt .venv\installed.txt >nul
)
set "OPEN=--open-browser"
if /i "%~1"=="--no-browser" set "OPEN="
"%PY%" app.py %OPEN% || goto failed
exit /b 0
:missing
echo Install 64-bit Python 3.11 to 3.13 on PATH. Python 3.13 is recommended.
goto failed
:media
echo Install FFmpeg including ffprobe on PATH.
:failed
echo Studio could not start. Check the message above.
pause
exit /b 1
