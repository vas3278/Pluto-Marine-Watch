# Pluto integration contract (development)

> Актуально 26.12.2026: Текущая userspace очередь 512×8192 B; это отдельный уровень от kernel slots (256). Предыдущий реальный RX подтверждён, причина редких переполнений ещё не установлена. При ENOBUFS явный gap/recovery. [Текущий статус](../docs/AREA06_FULL_BENCH.md).

Upstream baseline: use a recursive checkout of a chosen official plutosdr-fw release, including its exact HDL, Linux, and Buildroot submodule revisions. Record all revisions and the supported Vivado version before modifying it. Do not mix latest HDL with an older Linux tree.

Sources:
- https://github.com/analogdevicesinc/plutosdr-fw
- https://developer.analog.com/docs/hdl/projects/pluto/
- https://github.com/analogdevicesinc/hdl/tree/main/library/axi_dmac

## PL interface

Keep the AD936x SPI/control path and board-specific constraints. Feed PMW with simultaneous valid RX I/Q samples, with signed 16-bit I at bits 15:0 and Q at bits 31:16. Verify channel selection, sign extension and valid alignment against the pinned HDL revision. The receiver uses a 100 MHz processing clock. ADC clock crossing needs a loss-detecting asynchronous FIFO; no unsynchronized multi-bit buses. Any FIFO overflow invalidates the epoch.

Use an ADI AXI_DMAC stream-to-memory configuration with a 64-bit source, 8192-byte transfers, and PMW page TLAST. Verify the pinned IP's transfer length, TLAST and residue semantics. Preserve the stock DMA/control path until the custom path has been validated; whether both can fit the XC7Z010 is unknown. Assign a nonconflicting address and interrupt through the board design, not guessed constants. Never enable TX in the PMW receive-only service.

## Linux interface

Use DMAengine and coherent buffers owned by a kernel client driver. Do not expose arbitrary physical memory via /dev/mem. A dedicated character device should return an ordered byte stream of complete PMD1 pages, with blocking reads and explicit error on DMA fault or discontinuity. A single consumer owns the reset/acquisition epoch. Stop and terminate DMA synchronously before freeing buffers. Provide status for the FPGA sticky fault independent of page delivery; poll or interrupt it even when the stream stalls.

Initial ring target: 256 x 8192 bytes (2 MiB), about 0.43 seconds at the calculated nominal rate. This is a proposed starting point, not measured headroom. Never overwrite unread pages silently. Backpressure or ring overflow must become an explicit acquisition fault. Configure DMA and arm buffers before releasing the receiver reset. Reject a firmware/profile mismatch.

User space: pass the character device directly to ReceiverService --input-format dma_pages initially, or use the tested C extractor under a supervisor that propagates failures. No claim of production throughput until measured on the single-core ARM.

## Acceptance

1. Build pinned stock firmware and retain recovery image.
2. Run standalone full receiver synthesis and verify utilization/timing before integrating.
3. Validate ADC CDC and page DMA with synthetic counter data, including deliberate stalls.
4. Verify sequence, status, short reads, and fault propagation at the kernel/userspace boundary.
5. Check sustained 4.877 MB/s nominal traffic plus margin with archive and HTTP running.
6. Verify RF reception, sensitivity and overload at marine frequencies on actual hardware.
7. Only then generate and install a board-specific firmware image.

This is an integration contract, not an implemented board design or kernel driver. No Vivado or Pluto hardware results yet.
