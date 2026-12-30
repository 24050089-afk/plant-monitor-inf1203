@echo off
setlocal
set "LAS_ENV=%LOCALAPPDATA%\LeafAnnotationStudio\venv"
if not exist "%LAS_ENV%\Scripts\python.exe" (
  python -m venv "%LAS_ENV%" >nul 2>&1
  if not exist "%LAS_ENV%\Scripts\python.exe" py -3.12 -m venv "%LAS_ENV%" >nul 2>&1
  if not exist "%LAS_ENV%\Scripts\python.exe" py -3.13 -m venv "%LAS_ENV%" >nul 2>&1
  if not exist "%LAS_ENV%\Scripts\python.exe" py -3.14 -m venv "%LAS_ENV%" >nul 2>&1
)
if not exist "%LAS_ENV%\Scripts\python.exe" (
  echo Khong tim thay Python 64-bit. Cai Python 3.12 tro len va chay lai.
  exit /b 1
)
"%LAS_ENV%\Scripts\python.exe" -m pip install --disable-pip-version-check -r "%~dp0requirements.txt"
exit /b %errorlevel%
