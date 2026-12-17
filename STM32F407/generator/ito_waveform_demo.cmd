@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -B -X utf8 "scripts\ito_waveform_demo.py" %*
) else if exist "..\.venv\Scripts\python.exe" (
  "..\.venv\Scripts\python.exe" -B -X utf8 "scripts\ito_waveform_demo.py" %*
) else (
  python -B -X utf8 "scripts\ito_waveform_demo.py" %*
)
if errorlevel 1 pause
