@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -B -X utf8 "uart.py" %*
) else if exist "..\.venv\Scripts\python.exe" (
  "..\.venv\Scripts\python.exe" -B -X utf8 "uart.py" %*
) else (
  if exist "..\..\NPU_AI\.venv\Scripts\python.exe" (
    "..\..\NPU_AI\.venv\Scripts\python.exe" -B -X utf8 "uart.py" %*
  ) else if exist "..\..\.venv\Scripts\python.exe" (
    "..\..\.venv\Scripts\python.exe" -B -X utf8 "uart.py" %*
  ) else (
    python -B -X utf8 "uart.py" %*
  )
)
if errorlevel 1 pause
