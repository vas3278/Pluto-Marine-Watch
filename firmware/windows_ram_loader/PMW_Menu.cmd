@echo off
setlocal EnableExtensions DisableDelayedExpansion
title PMW Area06 RAM Bench
set "COPYBIN="
set "SSHBIN="
set "CLIENT="
echo Checking installed SSH clients...
>>"%PMW_LOG%" echo Checking OpenSSH and PuTTY.
call :openssh "%SystemRoot%\System32\OpenSSH"
if not defined CLIENT call :openssh "%SystemRoot%\Sysnative\OpenSSH"
if not defined CLIENT call :putty "%~dp0."
if not defined CLIENT call :putty "%ProgramFiles%\PuTTY"
if not defined CLIENT call :putty "%ProgramFiles(x86)%\PuTTY"
if not defined CLIENT for /f "delims=" %%P in ('where.exe pscp.exe 2^>nul') do if not defined CLIENT call :putty "%%~dpP."
if not defined CLIENT goto no_client
>>"%PMW_LOG%" echo Selected client: %CLIENT%
>>"%PMW_LOG%" echo SSH binary: "%SSHBIN%"
if not exist "%SystemRoot%\System32\choice.exe" goto no_choice

:address
echo.
set "PMW_IP="
set /p "PMW_IP=Pluto IPv4 [192.168.2.1]: "
if not defined PMW_IP goto default_address
setlocal EnableDelayedExpansion
set "BAD=!PMW_IP!"
set "BAD=!BAD:0=!"
set "BAD=!BAD:1=!"
set "BAD=!BAD:2=!"
set "BAD=!BAD:3=!"
set "BAD=!BAD:4=!"
set "BAD=!BAD:5=!"
set "BAD=!BAD:6=!"
set "BAD=!BAD:7=!"
set "BAD=!BAD:8=!"
set "BAD=!BAD:9=!"
set "BAD=!BAD:.=!"
if defined BAD goto invalid_address
endlocal
goto address_ready

:invalid_address
endlocal
echo Invalid address. Use digits and dots, or press Enter for the default.
goto address

:default_address
set "PMW_IP=192.168.2.1"

:address_ready
>>"%PMW_LOG%" echo Address accepted.
set "HOST=root@%PMW_IP%"
echo Client: %CLIENT%. Enter your Pluto password if prompted. Verify any host key prompt.

:menu
echo.
echo 1. Start receiver in stock mode
echo 2. Calibrate in independently confirmed quiet conditions
echo 3. Check receiver status and health
echo 4. Stop receiver; retain RAM archive
echo 6. Start calibrated mode with existing verified floors
echo 0. Exit
"%SystemRoot%\System32\choice.exe" /n /c 123460 /m "Select [1/2/3/4/6/0]: "
if errorlevel 7 goto menu
if errorlevel 6 exit /b 0
if errorlevel 5 goto existing
if errorlevel 4 goto stop
if errorlevel 3 goto status
if errorlevel 2 goto calibrate
if errorlevel 1 goto stock
goto menu

:stop
"%SystemRoot%\System32\choice.exe" /n /c NY /m "Stop receiver and keep archive in RAM? [N/Y]: "
if not errorlevel 2 goto menu
if errorlevel 3 goto menu
"%SSHBIN%" "%HOST%" "pmw-bench-stop"
if errorlevel 1 goto failure
goto menu

:calibrate
echo Only proceed in independently confirmed quiet conditions.
echo Do not transmit, disconnect the antenna, or change RF gain.
"%SystemRoot%\System32\choice.exe" /n /c NY /m "Confirm known quiet conditions and begin calibration? [N/Y]: "
if not errorlevel 2 goto menu
if errorlevel 3 goto menu
"%SSHBIN%" "%HOST%" "pmw-bench-calibrate --confirm-known-quiet"
if errorlevel 1 goto failure
echo Calibration completed. Use option 3 to verify receiver readiness.
goto menu

:existing
echo Only reuse existing floors if antenna, gain and RF conditions are unchanged.
"%SystemRoot%\System32\choice.exe" /n /c NY /m "Confirm existing calibration still valid? [N/Y]: "
if not errorlevel 2 goto menu
if errorlevel 3 goto menu
"%SSHBIN%" "%HOST%" "pmw-bench-calibrate --validate && pmw-bench-stop && PMW_BENCH_CALIBRATED=1 pmw-bench-start"
if errorlevel 1 goto failure
echo Calibrated start requested. Use option 3 to verify receiver readiness.
goto menu

:status
"%SSHBIN%" "%HOST%" "pmw-bench-status; wget -qO- http://127.0.0.1:8091/api/v1/health; result=$?; echo; exit $result"
if errorlevel 1 goto failure
goto menu

:stock
"%SSHBIN%" "%HOST%" "pmw-bench-start"
if errorlevel 1 goto failure
goto menu

:failure
echo Operation did not complete successfully. Read the message above; check option 3.
goto menu

:no_client
>>"%PMW_LOG%" echo No supported SSH client pair found.
echo Windows OpenSSH Client or the PuTTY pair pscp.exe and plink.exe is required.
echo No software was downloaded and no device was accessed.
pause
exit /b 1

:no_choice
echo Windows choice.exe missing; unable to display confirmation menu.
>>"%PMW_LOG%" echo Missing choice.exe.
exit /b 1

:openssh
if not exist "%~1\scp.exe" exit /b 0
if not exist "%~1\ssh.exe" exit /b 0
set "COPYBIN=%~1\scp.exe"
set "SSHBIN=%~1\ssh.exe"
set "CLIENT=OpenSSH"
exit /b 0

:putty
if not exist "%~1\pscp.exe" exit /b 0
if not exist "%~1\plink.exe" exit /b 0
set "COPYBIN=%~1\pscp.exe"
set "SSHBIN=%~1\plink.exe"
set "CLIENT=PuTTY"
exit /b 0
