# Programmable route bank: first RTL block
Two banks of up to 96 entries, ascending FFT bin and digital bit.
Dense ID is entry index. Stage begin with count, write entries, commit
atomically only while receiver_stopped. Invalid count, duplicate or
unordered bins, partial writes, overlapping commands and live writes
reject without replacing active bank. Reset invalidates both logical
plans; software must load factory or last-known-good after power-up.
Readback port enables comparison with manifest; checksum and AXI-Lite
register mapping remain future work. This block is standalone, not
yet wired into the PFB backend or DMA. Current static backend and
synthesis targets are unchanged. Next: traverse route IDs at FFT
output instead of a static next-bin table, carry route kind with IQ,
use dense IDs for DMA and metrics, verify frame deadline, capacity
and safe activation before replacing static receiver.
