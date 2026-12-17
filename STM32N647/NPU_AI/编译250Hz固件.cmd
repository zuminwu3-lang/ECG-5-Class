@echo off
cd /d "%~dp0"
"..\.venv\Scripts\python.exe" -X utf8 "Tools\build_native.py"
if errorlevel 1 pause
