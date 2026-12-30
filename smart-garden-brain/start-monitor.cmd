@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -NonInteractive -File "%~dp0start-lan.ps1"
exit /b %errorlevel%
