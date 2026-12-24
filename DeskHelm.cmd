@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Install the Windows dependencies first. See WINDOWS.md.
  pause
  exit /b 1
)
if "%~1"=="" (
  start "" ".venv\Scripts\pythonw.exe" -X utf8 "%~dp0windows.py" --tray
  exit /b
)
".venv\Scripts\python.exe" -X utf8 windows.py %*
