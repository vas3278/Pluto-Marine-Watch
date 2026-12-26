# Standard 04 programmable route bank

> Актуально 26.12.2026: Area06/30 использует тот же route-bank ABI с физической ёмкостью 30. Заголовок Standard 04/36 ниже относится к исходному проектному контракту. [Текущий статус](../docs/AREA06_FULL_BENCH.md).

Standard 04 builds two banks of 36 entries. Each selected physical frequency
occupies one slot, regardless of route kind. An entry is a 512-point FFT bin
and a voice/digital bit. The active plan is the ascending-bin list; the entry
index is the zero-based dense DMA ID for this epoch. A second bank stages a
replacement. Begin with a valid count, append exactly that many entries and
commit only while the receiver is held stopped. Duplicate/descending bins,
invalid counts, incomplete transactions and writes during acquisition must
not replace the active table.

Readback must agree with the plan before start. Datapath reset clears the
stream/session state but not the committed table; global reset makes the
table invalid. See the [register map](../protocol/EPOCH_CONTROL.md) and
[activation order](PLAN_ACTIVATION.md). Compact/legacy paths remain outside
this change. This contract does not establish physical timing, valid RF
operation or sustained DMA throughput.
