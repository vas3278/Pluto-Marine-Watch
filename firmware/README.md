# PMW BENCH build gate

> Актуально 26.12.2026: Теперь есть полный RAM-only Area06/30 пакет; прежний stock/standalone workflow ниже сохранён для разработки. [RAM overlay](ram_overlay/README.md) воспроизводим только от закреплённого базового DFU; не заявлять clean build или flash. [Текущий статус](../docs/AREA06_FULL_BENCH.md).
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
   gates succeed. These historical clean-build scripts are preparation; see the verified RAM overlay workflow above.

### Full Pluto RX-only board input, Standard 30

The receiver core closed 100 MHz out of context at `3928103` (Vivado
2022.2, setup +0.052 ns and hold +0.041 ns). That checkpoint is reference
evidence, not a Pluto bitstream. The board build uses the same RTL and
profile fingerprint, rebuilding against the pinned ADI HDL tree. The full
stock + PMW build was rejected at placement (30,424 LUT, 133 DSP; device
limits 17,600/80). The RX-only overlay removes the duplicate stock streaming
paths. Confirm utilization on the complete board, not the standalone core.
This dedicated image does not expose the original raw-IQ streaming or TX
DMA paths. Use stock recovery firmware for conventional Pluto streaming.
Keep RX SPI calibration and the PMW receiver controls; DT must match this
shell before a bootable image is built.

```sh
python firmware/package_pluto_board.py --hdl /path/to/pinned/hdl --out PMW_Pluto_Standard30_Vivado_INPUT.zip
```

Extract to a new short local path. Run `build_pmw_pluto.cmd` from the
Vivado 2022.2 command prompt, or launch it via `exec cmd.exe /c start
build_pmw_pluto.cmd` in Vivado Tcl after changing to the extraction
directory. Return the board reports even if the build fails.

The staging manifest carries the hardware capacity and profile digest.
`pmw_profile_dt.h` is an inert export of the same identity for subsequent
device-tree work, not an installed overlay. Once the board design has
been validated, the DT must pair `pmw,profile-id` with
`pmw,route-capacity = <30>`, and the Standard receiver service must use
`--standard-capacity 30`. A standalone or full board checkpoint is not
a flashable image. The inert RX-only DTS and runtime checks are documented in
[RX-only host contract](PMW_PLUTO_RX_ONLY_HOST.md); do not install firmware until the board build and
Linux/DT packaging have been checked.
