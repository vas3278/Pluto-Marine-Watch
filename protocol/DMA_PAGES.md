# Fixed DMA pages v1

> Актуально 26.12.2026: Area06 gate исключает PMD1 header handshake пока reset удерживается. Формат PMD1/PMW2, sequence/trailer и ABI не изменены; ENOBUFS на userspace уровне ведёт к явной новой эпохе, не скрытому продолжению. [Текущий статус](../docs/AREA06_FULL_BENCH.md).

The PMW2 compact stream is carried in fixed 8192-byte DMA pages, 1024 little-endian 64-bit words. Word 0 is 0x0000000131444d50 (PMD1 magic and version 1). Word 1 is the unsigned sequence number starting at zero. Words 2..1022 are 8168 bytes of contiguous PMW2 stream; record boundaries may cross pages. Word 1023 has sticky upstream fault in bit 0, all other bits zero. AXI TLAST is asserted only on word 1023. The downstream reader validates the full page before releasing its payload. Sequence discontinuity, invalid header/trailer, short page or fault is a hard stream error. No silent resynchronization. Hardware and reader start in the same reset epoch. A separate status register is still required to detect an upstream fault if the stream ceases before the next page completes.

Nominal overhead is 24/8192 = 0.293% of transferred bytes. At 4.863 MB/s compact data, approximately 4.877 MB/s on DMA. At that rate a page fills in about 1.68 ms. These are estimates, not measured hardware performance.

This initial format assumes uninterrupted acquisition. No timeout or padding is inserted; a partial page at shutdown cannot be delivered by this implementation. A final-drain mechanism and driver-level fault monitoring remain necessary. The DMA controller/driver is not implemented here.
