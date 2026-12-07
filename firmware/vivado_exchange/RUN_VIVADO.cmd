@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0RUN_VIVADO.ps1"
set RC=%ERRORLEVEL%
pause
exit /b %RC%
