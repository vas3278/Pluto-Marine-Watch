# PMW BENCH build gate
Pinned ADI v0.38 / Vivado 2022.2. Standard 04 targets up to 36 active
physical routes with a stopped-only programmable table. The default selection
is 30 voice + 6 digital, from the 93-frequency ARM catalog. A standalone
resource probe is not proof of dynamic-route behavior on the actual board.
Keep each Vivado RESULT tied to the INPUT manifest revision; updating the
receiver runtime, web UI or tests does not change an already running probe.
1. Standalone synthesis and place/route: manually dispatch Hardware
   feasibility workflow on a trusted Linux self-hosted runner labelled
   vivado-2022.2, with Vivado on PATH. The workflow never publishes firmware.
2. Build clean stock baseline:
   python3 firmware/build_baseline.py --work /absolute/build/path --vivado-settings /opt/Xilinx/Vivado/2022.2/settings64.sh
   This is strictly STOCK firmware, not PMW. Install upstream build
   dependencies per pinned ADI README first. Keep stock recovery files.
3. Inspect resource/timing reports; then integrate pinned ADI HDL, RX
   clock/CDC, DMA, DT, kernel client and ARM service. Do not generate
   a PMW-labelled image from stock binaries. No bootloader update.
4. Only package a bench image after hardware-specific build and timing
   gates succeed. Current scripts are preparation, not a PMW build.
