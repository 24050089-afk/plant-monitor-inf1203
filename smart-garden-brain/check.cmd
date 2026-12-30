@echo off
cd /d "%~dp0"
setlocal
set "PYTHONUTF8=1"
set "PYTHON=python"
if exist ".venv-train\Scripts\python.exe" set "PYTHON=.venv-train\Scripts\python.exe"
"%PYTHON%" -m compileall -q run.py plant_monitor training tests
if errorlevel 1 exit /b 1
where node >nul 2>nul
if not errorlevel 1 (
    for %%F in (web\*.js ..\smart-garden-tester\app.js tests\*.mjs) do (
        node --check "%%F" || exit /b 1
    )
) else (
    echo SKIP JavaScript checks: Node.js unavailable
)
"%PYTHON%" -m unittest discover -s tests -v
exit /b %errorlevel%
