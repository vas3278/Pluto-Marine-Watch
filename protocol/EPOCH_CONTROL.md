# PMW epoch control v1 (development)
32-bit little-endian register offsets, no fixed physical address until board integration.
0x00 ID 0x504d5731; 0x04 ABI 1; 0x08 profile ID (build-defined); 0x0c status bit0 running, bit1 reset-ready, bit2 sticky fault; 0x10 epoch counter.
Write 0 to command port (proposed offset 0x14): hold reset and clear fault. Write 1: start only after >=15 processing cycles and external reset_ready. All other writes ignored. Fault stops run and latches until explicit reset.
Core is in processing clock domain. AXI-Lite bridge must transfer commands exactly once and status coherently; reset_ready must acknowledge all domains including ADC FIFO. No address or interrupt assigned yet.
Driver sequence: verify ID/ABI/profile; command reset; terminate/synchronize previous DMA; wait reset-ready; queue 256 pages; issue pending; command start; verify running and epoch increment. Stop: command reset before terminating DMA. Fault must be polled even if no page arrives; discard partial page. This is a contract, not yet integrated MMIO or a deployable driver.
