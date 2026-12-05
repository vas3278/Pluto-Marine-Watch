# ADC CDC reference (P0.1, implementation)
pmw_async_iq_fifo accepts paired signed I16/Q16 in a 32-bit word, I low.
The ADC-domain enable must be held stable for an epoch and asserted only
after DMA is armed. Samples before adc_armed are intentionally outside
the epoch. Both clocks must run; reset is common, async assert and local
synchronous release. Stop/reset both sides together; no independent
pointer reset. An overflow is sticky and invalidates the entire epoch,
including in-flight output; the consumer must monitor core_fault even if
no more pages arrive. Fault propagation takes synchronizer cycles.

Gray pointers are synchronized through two ASYNC_REG flops; data uses
dual-clock RAM, synchronous read and a held output register. Default
depth 1024 words is provisional, not measured stall headroom. The
testbench uses depth 16 to exercise wrap and overflow repeatedly.
Actual AD936x format, acquisition enable, board wrapper and DMA fault
integration remain open. No CDC signoff from functional simulation:
board constraints must bound Gray bus skew/max delay from source
registers to first synchronizer stage, with clocks and reset constraints
appropriate to the pinned ADI design. Verify report_cdc, RAM inference,
timing and physical CDC before accepting hardware.
