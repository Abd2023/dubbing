@echo off
setlocal
cd /d "%~dp0"
where nvidia-smi >nul 2>nul || goto gpu
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
  python -m venv .venv || goto failed
  "%PY%" -m pip install -r requirements.txt || goto failed
)
"%PY%" -c "import cloning; raise SystemExit(cloning.interpreter() is None)"
if errorlevel 1 (
  echo Installing a separate CUDA speech environment...
  "%PY%" -m venv runtime\clone-env || goto failed
  runtime\clone-env\Scripts\python.exe -m pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124 || goto failed
  runtime\clone-env\Scripts\python.exe -m pip install chatterbox-tts==0.1.7 || goto failed
)
set "HF_HUB_DISABLE_XET=1"
"%PY%" cloning.py || goto failed
echo Cloning installed. Refresh Studio or run start.bat.
pause
exit /b 0
:gpu
echo Install a compatible NVIDIA driver before setting up cloning.
:failed
echo Cloning setup failed. See the error above.
pause
exit /b 1
