@echo off
setlocal
cd /d "%~dp0"
set "LAS_ENV=%LOCALAPPDATA%\LeafAnnotationStudio\venv"
if not exist "%LAS_ENV%\Scripts\python.exe" call "%~dp0setup.bat"
if errorlevel 1 goto setup_failed
"%LAS_ENV%\Scripts\python.exe" -c "import PySide6, cv2, numpy" >nul 2>&1
if errorlevel 1 call "%~dp0setup.bat"
if errorlevel 1 goto setup_failed
"%LAS_ENV%\Scripts\python.exe" "%~dp0app.py"
if errorlevel 1 pause
exit /b %errorlevel%

:setup_failed
echo Khong cai duoc moi truong Python. Kiem tra Python 64-bit va ket noi mang, sau do chay setup.bat.
pause
exit /b 1
