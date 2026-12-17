@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -B -X utf8 "scripts\uart_stm32.py" %*
) else if exist "..\.venv\Scripts\python.exe" (
  "..\.venv\Scripts\python.exe" -B -X utf8 "scripts\uart_stm32.py" %*
) else (
  python -B -X utf8 "scripts\uart_stm32.py" %*
)
if errorlevel 1 pause
