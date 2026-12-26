# Pluto full-board Vivado candidate

> Актуально 26.12.2026: Полная RX-only Area06/30 успешно routed на 100 МГц. Нынешний полный RAM-образ использует именно этот FPGA, Linux/DTB неизменны относительно AIS bench. Повторный Vivado не нужен для 24-файлового userspace overlay; clean build ещё требует восстановления точного kernel/native DMA C. [Текущий статус](../docs/AREA06_FULL_BENCH.md).

Extract the complete staged Windows package into a fresh short path (for example
C:\pmw\board). In a Vivado 2022.2-enabled Windows command prompt, run
`build_pmw_pluto.cmd`. No Linux tools, make, Git, or Python are required on the
Vivado host. This command packages the pinned ADI libraries, constructs the full
Pluto BD, then synthesizes, places, and routes for xc7z010clg225-1. Unlike the
standalone benchmark, it includes the stock RX/TX, DDR, and board pin constraints.

The PMW tap uses AD9361 pre-decimator I0/Q0 (I in the low word), both RX valid
strobes and the AD9361 sample clock. PS FCLK0 drives PMW control/processing and
DMA at 100 MHz. Its AXI-Lite control window is 0x43c10000; PMW S2MM ADI DMAC
registers are at 0x7c450000, destination is PS HP0 DDR, and interrupt is ps-10.
The input sample rate is configured by the companion ARM runtime; the PL
connection does not force the AD9361 to 12.8 MS/s.

Before writing any bitstream, the script requires complete routing, nonnegative
setup and hold, no clockless or unconstrained internal endpoints, and no
error/critical-warning DRC. Review `board_output/cdc.rpt` and
`clock_interaction.rpt`, including the asynchronous RX FIFO and AD9361 clock
relationships. A knowledgeable reviewer must explicitly confirm that report
before running `build_pmw_pluto.cmd --cdc-reviewed`. This opens the routed
checkpoint and reruns the automatic gates before writing `pmw_pluto.bit`.
Do not use the review switch to override a failing clock/CDC check. The bit
is a candidate only, not a Pluto firmware update or evidence of hardware
validation. Send the reports and Vivado log back for review; do not flash it
without a matched runtime/device tree and receiver bench validation.

The staged tree is writable during ADI IP packaging. Re-extract the original
bundle to retry a full build without stale output.
