# Compact DMA v2 (prototype)

> Актуально 26.12.2026: ABI без изменений; активный Area06 профиль 30, IQ24 для цифровых маршрутов. Записи/формат не подменяют сведения о качестве UTC. [Текущий статус](../docs/AREA06_FULL_BENCH.md).

Little-endian 16-byte header: magic u32 0x32574d50, kind u8, dense channel u8, count u8, flags u8, start u64.
PCM kind 1: count 32, flags 0, start is absolute PCM index from reset, 32 signed little-endian 16-bit samples. Reconstruct ADC frame as floor(index*25/8)*hop. IQ kind 2: count 32, flags 0, start is PFB frame ordinal from reset, 32 pairs of signed little-endian 24-bit I,Q. Metric kind 3: count 1, start is absolute ADC frame index, flags and two u64 sums as in DMA32. All lengths are multiples of eight. No additional padding. Partial groups are not valid v2 records. Hardware must signal loss/reset out of band and never silently rebase timestamps. Groups may arrive in different order across channels; per-channel monotonicity mandatory. Metric watermarks remain required for PCM alignment.

Standard 04 uses dense IDs 0 through active_count−1, at most 35. The active map is sorted by FFT bin; the catalog position is not a DMA ID. The same DMA ID may map to a different physical frequency and mode in a new epoch. PMW2 does not signal a plan change in-band: match the input to the committed map and use a fresh reader on restart. The wire layout remains unchanged.

Default Standard 04 (30 voice + 6 digital): PCM 1.200 MB/s, IQ 1.950 MB/s, metrics 0.1152 MB/s, total 3.2652 MB/s before page overhead. The 36-digital bound is 11.8152 MB/s before page overhead. These are estimates, not measurements. DMA32 remains available for diagnosis.

Implementation stages: reference decoder, per-channel block collector, AXI scheduler with metric FIFO, fixed DMA transfer framing and status registers, native ARM reader, hardware validation. No board bitstream yet.

Timestamp correction: the causal polyphase FIR produces output ordinal k when input index floor(25*k/8) is available, using phase (25*k)%8. Earlier draft ceil mapping was inconsistent with actual arithmetic and failed at PCM ordinal 1. This is a prototype contract correction; old synthetic DMA32 captures using ceil must be regenerated. PMW2 ordinal payload layout is unchanged.
