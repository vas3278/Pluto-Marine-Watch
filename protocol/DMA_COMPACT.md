# Compact DMA v2 (prototype)

Little-endian 16-byte header: magic u32 0x32574d50, kind u8, dense channel u8, count u8, flags u8, start u64.
PCM kind 1: count 32, flags 0, start is absolute PCM index from reset, 32 signed little-endian 16-bit samples. Reconstruct ADC frame as floor(index*25/8)*hop. IQ kind 2: count 32, flags 0, start is PFB frame ordinal from reset, 32 pairs of signed little-endian 24-bit I,Q. Metric kind 3: count 1, start is absolute ADC frame index, flags and two u64 sums as in DMA32. All lengths are multiples of eight. No additional padding. Partial groups are not valid v2 records. Hardware must signal loss/reset out of band and never silently rebase timestamps. Groups may arrive in different order across channels; per-channel monotonicity mandatory. Metric watermarks remain required for PCM alignment.

At 90 voice channels and 3 digital channels: PCM 3.600 MB/s, IQ 0.975 MB/s, metrics 0.288 MB/s = 4.863 MB/s before DMA framing or fault/status overhead. This is a calculation, not measured hardware performance. DMA32 remains available for diagnosis.

Implementation stages: reference decoder, per-channel block collector, AXI scheduler with metric FIFO, fixed DMA transfer framing and status registers, native ARM reader, hardware validation. No board bitstream yet.

Timestamp correction: the causal polyphase FIR produces output ordinal k when input index floor(25*k/8) is available, using phase (25*k)%8. Earlier draft ceil mapping was inconsistent with actual arithmetic and failed at PCM ordinal 1. This is a prototype contract correction; old synthetic DMA32 captures using ceil must be regenerated. PMW2 ordinal payload layout is unchanged.
