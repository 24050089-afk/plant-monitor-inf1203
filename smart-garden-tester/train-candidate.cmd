@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
set "ROOT=%~dp0..\smart-garden-brain"
set "PYTHON=%ROOT%\.venv-train\Scripts\python.exe"
if not exist "%PYTHON%" (
  echo Khong tim thay moi truong train: %PYTHON%
  echo Xem README.md trong thu muc smart-garden-brain.
  pause
  exit /b 1
)
"%PYTHON%" "%ROOT%\training\learning_round.py" %*
if errorlevel 1 (
  echo Train chua hoan tat. Xem thong bao loi o tren.
  pause
  exit /b 1
)
pause
