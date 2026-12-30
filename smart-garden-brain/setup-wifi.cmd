@echo off
cd /d "%~dp0"
".venv-train\Scripts\python.exe" -X utf8 setup_wifi.py
if errorlevel 1 pause
