# PMW epoch control v1 (development)

> Актуально 26.12.2026: Area06 подавляет PMD1 ready/valid/last во время reset, новая эпоха после типизированного отказа только штатным stop/restart. ABI без изменений. [Текущий статус](../docs/AREA06_FULL_BENCH.md).
32-bit little-endian register offsets, no fixed physical address until board integration.
0x00 ID 0x504d5731; 0x04 ABI 1; 0x08 profile ID (build-defined); 0x0c status bit0 running, bit1 reset-ready, bit2 sticky fault; 0x10 epoch counter.
Write 0 to command port (proposed offset 0x14): hold reset and clear fault. Write 1: start only after >=15 processing cycles and external reset_ready. All other writes ignored. Fault stops run and latches until explicit reset.
Core is in processing clock domain. AXI-Lite bridge must transfer commands exactly once and status coherently; reset_ready must acknowledge all domains including ADC FIFO. No address or interrupt assigned yet.
Driver sequence: verify ID/ABI/profile; command reset; terminate/synchronize previous DMA; wait reset-ready; queue 256 pages; issue pending; command start; verify running and epoch increment. Stop: command reset before terminating DMA. Fault must be polled even if no page arrives; discard partial page. This is a contract, not yet integrated MMIO or a deployable driver.

## Standard 04 route registers

Standard 04 adds a two-bank route table with capacity 36. Staging and commit
are accepted only while stopped. All writes to this register, including
readback selection, require all four AXI-Lite byte strobes. Offsets
are byte addresses; all unspecified bits in commands are reserved (zero).
Legacy static cores do not implement this extension.

- Write `0x18`: `0x10000000 | count` begins staging (1–36 entries);
  `0x20000000 | (digital << 9) | fft_bin` appends one entry;
  `0x30000000` commits a complete table;
  `0x40000000 | route_id` selects an entry for readback.
- Read `0x18`: active count bits 7:0, active digital count bits 15:8,
  active valid bit 16, stage busy bit 17, stage error bit 18.
- Read `0x1c`: FFT bin bits 8:0, digital bit 9, entry valid bit 10.

Strictly increasing bins use a dense zero-based route ID. Do not start with an
invalid map or an open staging transaction. Reset of the datapath/epoch
clears I/Q and DMA state without discarding the active map; global reset
invalidates it. Verify readback and retain errors as diagnostics. Do not
claim physical hot switching or timing signoff from this register contract.
