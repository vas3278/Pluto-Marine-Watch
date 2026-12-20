#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [[ -e RESULT || -e PMW_Vivado_RESULT.zip || -e PMW_Vivado_REPORTS.zip ]]; then
  echo "Use a fresh extraction directory" >&2
  exit 1
fi
mkdir RESULT
cp INPUT_MANIFEST.json RESULT/
code=1
vivado="${PMW_VIVADO:-vivado}"
if ! sha256sum --strict -c INPUT_SHA256SUMS >RESULT/input_check.txt 2>&1; then
  echo "Input checksum verification failed" >RESULT/launcher_error.txt
elif "$vivado" -version >RESULT/version.txt 2>&1 && grep -Eq 'Vivado v2022\.2([^0-9]|$)' RESULT/version.txt; then
  set +e
  "$vivado" -mode batch -source fpga/synthesis/synth_receiver.tcl -log "$PWD/RESULT/vivado.log" -journal "$PWD/RESULT/vivado.jou" -tclargs generated >RESULT/console.txt 2>&1
  code=$?
  set -e
fi
find generated -maxdepth 1 -type f \( -name '*.rpt' -o -name '*.dcp' \) -exec cp {} RESULT/ \;
printf '{"exit_code":%s,"scope":"standalone_receiver_not_board"}\n' "$code" >RESULT/status.json
(cd RESULT && zip -q ../PMW_Vivado_REPORTS.zip ./* -x '*.dcp')
(cd RESULT && zip -q ../PMW_Vivado_RESULT.zip ./*)
printf 'Return PMW_Vivado_REPORTS.zip (exit %s); keep PMW_Vivado_RESULT.zip locally.\n' "$code"
exit "$code"
