@echo off
setlocal EnableExtensions DisableDelayedExpansion
title PMW Area06 SQL RAM Bench
echo PMW Area06 SQL RAM Bench
set "PMW_LOG=%~dp0PMW_startup.log"
echo PMW launcher started.>"%PMW_LOG%" 2>nul
if errorlevel 1 set "PMW_LOG=%TEMP%\PMW_startup.log"
echo PMW launcher started.>"%PMW_LOG%"
echo Startup log: "%PMW_LOG%"
if not exist "%~dp0PMW_Menu.cmd" goto missing
"%ComSpec%" /d /c call "%~dp0PMW_Menu.cmd"
set "PMW_RESULT=%errorlevel%"
>>"%PMW_LOG%" echo Menu exit code: %PMW_RESULT%
echo.
echo Menu exited with code %PMW_RESULT%. See log: "%PMW_LOG%"
pause
exit /b %PMW_RESULT%

:missing
echo PMW_Menu.cmd missing. Extract the entire ZIP.
>>"%PMW_LOG%" echo PMW_Menu.cmd missing.
pause
exit /b 1
