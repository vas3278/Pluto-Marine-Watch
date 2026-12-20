PMW standalone FPGA resource/timing probe. Not a Pluto firmware or board bitstream.
Extract to a short new local path. Windows: open Vivado 2022.2 command prompt, run RUN_VIVADO.cmd; alternatively set PMW_VIVADO to full path of vivado.bat. Linux: bash RUN_VIVADO.sh (requires zip and sha256sum; use trusted input archive).
Return PMW_Vivado_REPORTS.zip even on failure. It contains the input manifest, logs and all available reports, without large checkpoints. PMW_Vivado_RESULT.zip retains available checkpoints for local debugging. No bitstream is produced at this stage. Both launchers verify input hashes before invoking Vivado; checksum failures return diagnostics.
Do not rerun in same extracted directory. No board flashing.

Standard: the standalone HDL uses the active route-slot capacity listed in INPUT_MANIFEST.json (hardware_channels: 36 or 30) with a runtime AXI route table. The out-of-context probe does not assign those interfaces to board pins. Do not interpret it as a board I/O, CDC, RF or DMA test. For comparison with Standard 03, retain generated reports even if placement fails.

Default comparison: 100 MHz and the same Vivado implementation strategy as Standard 08. The report ZIP records the chosen settings in probe_settings.rpt. For a separate, fresh extraction only: set PMW_PROBE_PHYS_OPT=1 to try post-place Explore at the same clock, or PMW_PROBE_MHZ=95 for a relaxed standalone timing diagnostic. Leave both unset for the first run. A 95 MHz timing pass is not hardware acceptance or a change to the board clock or ADC rate.

In addition to full critical-path examples, timing_subsystems_routed.rpt groups up to 4000 failing setup endpoints by source and destination subsystem; it does not replace the timing summary or setup/hold gates.
