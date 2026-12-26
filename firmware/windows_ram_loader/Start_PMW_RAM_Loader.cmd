@echo off
cd /d "%~dp0"
where py.exe >nul 2>nul || (
  echo Python 3 for Windows is not installed or py.exe is not in PATH.
  pause
  exit /b 1
)
py -3 pluto_ram_loader.py
if errorlevel 1 pause
