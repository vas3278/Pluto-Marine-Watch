# Runtime FFT route traversal

> Актуально 26.12.2026: На полном испытательном устройстве применяется Standard/30, остальные 36-route описания сохраняются как отдельная проектная конфигурация. FFT/hop/mathematics unchanged. [Текущий статус](../docs/AREA06_FULL_BENCH.md).

Standard 04 uses a stopped, staged route bank and a fixed maximum of 36 active
physical frequencies. The FFT backend traverses the active map by dense
route ID, with entries sorted by bin. Its lookup can prefetch the **next**
entry on an accepted output edge, so metadata for the current IQ transfer
must come from the current route, not directly from a prefetched lookup.
Holding a stalled transfer must retain the sample, bin, current dense ID and
kind together. Digital and voice collectors must produce the same identities
the ARM received from the committed map.

The separation of active count from pool capacity matters: a factory mix
does not set the size of the PCM/IQ path, and a user plan may be entirely
voice or entirely digital. Check first/last IDs, stalled DMA, alternating
kinds and change of type on the same dense slot across epochs. Do not carry
a partial transfer into the next epoch.

The standalone Vivado target is a receiver test configuration, not a board
bitstream. Standard is synthesized out of context to measure AXI/ADC/DMA logic
as internal block interfaces, not to attempt to assign those signals to
package pins. Board I/O, CDC and actual timing need separate reports. No placement, timing, RF or sustained DMA capability claim follows
from these descriptions or from successful host tests.
