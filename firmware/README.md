# PMW BENCH build gate
Pinned ADI v0.38 / Vivado 2022.2. First target is the already simulated
static Marine Default Standard 87 voice + 6 IQ, all 93 metrics.
Dynamic routes are not required for first hardware bring-up.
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
