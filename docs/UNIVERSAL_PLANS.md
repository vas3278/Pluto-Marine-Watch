# Universal receiver plans

> Актуально 26.12.2026: Реальный текущий потолок Standard/30 — 30. Полный каталог 93 частот и отдельная цель 36 сохраняются. [Текущий статус](../docs/AREA06_FULL_BENCH.md).

Standard 04 has a hardware and compiler ceiling of **36 simultaneous physical
frequencies**, including both voice and digital routes. The full candidate marine
catalog remains on ARM: 93 physical frequencies, 87 voice and six digital.
The factory Standard activation is an explicit subset; non-selected catalog
entries stay available. The factory list is not a regulatory recommendation.
Custom plans use the same hardware and must select 1–36 distinct frequencies;
reject over-capacity and duplicate requests, never silently truncate or
replace them. Priority metadata assists selection; it does not rotate the
active receiver or evict a route.

Input is JSON channels and/or grids (start, step, count, mode, prefix), not
arbitrary code. Standard keeps 12.8 MS/s, FFT512, hop 256 and a 100 MHz core
target: 50,000 channelizer frames/s and nominally 2,000 core cycles/frame.
The compiler accepts a common 25 kHz raster and calculates a compatible LO
inside the declared RF window and guard; it rejects off-grid and out-of-span
requests. 12.5 kHz and fractional DDC are separate work. Extended tuning is
explicit and experimental, not a statement of sensitivity or passband
performance. AIS/DSC/ASM/AMRD labels are route modes, not decoder claims.

Logical channel labels and catalog positions are not DMA IDs. Active entries
are sorted by ascending FFT bin and numbered densely starting at zero. The
whole list plus route kinds is the plan; the same dense ID may refer to a
different RF frequency or kind in a new epoch. Keep stream settings and
software mapping consistent across a plan change. See
[plan activation](PLAN_ACTIVATION.md) and the [epoch protocol](../protocol/EPOCH_CONTROL.md).

At the existing accounting rates, 36 digital routes and metrics yield an
estimated 11,815,200 B/s before page overhead; 36 voice routes yield
1,555,200 B/s. These are design estimates, not evidence that the worst-case
mix fits memory or meets processing, DMA or RF budgets. Every route is meant
to produce common metrics and digital IQ must not be gated by voice squelch.
Compact remains the earlier experimental profile and is not part of this run.
