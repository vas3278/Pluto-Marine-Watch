PMW standalone FPGA resource/timing probe. Not a Pluto firmware or board bitstream.
Extract to a short new local path. Windows: open Vivado 2022.2 command prompt, run RUN_VIVADO.cmd; alternatively set PMW_VIVADO to full path of vivado.bat. Linux: bash RUN_VIVADO.sh (requires zip and sha256sum; use trusted input archive).
Return PMW_Vivado_REPORTS.zip even on failure. It contains the input manifest, logs and all available reports, without large checkpoints. PMW_Vivado_RESULT.zip retains available checkpoints for local debugging. No bitstream is produced at this stage. Both launchers verify input hashes before invoking Vivado; checksum failures return diagnostics.
Do not rerun in same extracted directory. No board flashing.

Standard: the standalone HDL uses 36 active route slots with a runtime AXI route table. The out-of-context probe does not assign those interfaces to board pins. Do not interpret it as a board I/O, CDC, RF or DMA test. For comparison with Standard 03, retain generated reports even if placement fails.
