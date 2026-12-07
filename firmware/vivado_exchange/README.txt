PMW standalone FPGA resource/timing probe. Not a Pluto firmware or board bitstream.
Extract to a short new local path. Windows: open Vivado 2022.2 command prompt, run RUN_VIVADO.cmd; alternatively set PMW_VIVADO to full path of vivado.bat. Linux: bash RUN_VIVADO.sh (requires zip; use trusted input archive).
Return PMW_Vivado_RESULT.zip even on failed synthesis. It contains original input manifest, logs, reports and available checkpoints. No bitstream is produced at this stage. Windows verifies input hashes; Linux launcher currently does not.
Do not rerun in same extracted directory. No board flashing.
