@echo off
setlocal
cd /d "%~dp0"
where vivado.bat >nul 2>nul || (
  echo Vivado 2022.2 not found on PATH. Use its Command Prompt.
  exit /b 1
)
call vivado.bat -mode batch -source build_pmw_pluto.tcl -log pmw_board_vivado.log -journal pmw_board_vivado.jou -tclargs %*
set "PMW_BUILD_RC=%errorlevel%"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0collect_pmw_pluto_reports.ps1" -BuildExitCode %PMW_BUILD_RC%
set "PMW_REPORT_RC=%errorlevel%"
if not "%PMW_REPORT_RC%"=="0" echo Report ZIP failed. Save board_output and pmw_board_vivado.log manually.
if not "%PMW_BUILD_RC%"=="0" exit /b %PMW_BUILD_RC%
exit /b %PMW_REPORT_RC%
