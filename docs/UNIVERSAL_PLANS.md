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

## Named plan library and per-route ARM enable (requirements 27.12.2026)

The operator can select a ready named plan (Marine, LPD, HAM 2 m, HAM 0.7 m, River, user-defined) or build/clone one using a grid dialog: start, step, inclusive end or count, channel prefix/initial number, mode. A larger catalogue is not a hardware plan: explicitly select 1–30 on the current board (36 only in its separate qualified profile). Keep regional allocations and sources versioned; do not silently substitute off-grid entries. The existing JSON `grids` compiler already expands start/step/count with a prefix; the embedded editor presently only exposes marine selection/validation/export, not the general dialog, stored presets or activation.

For Standard, all active frequencies in one plan must share one 25 kHz raster (relative offset to the lowest frequency, not necessarily absolute zero) and fit the guarded 12.8 MS/s span at one verified LO; 12.5 kHz and fractional grids are not yet supported simultaneously. A 12.5 kHz catalogue may have explicitly chosen entries from one common 25 kHz raster, never implicit every-other-channel selection. LPD/HAM/River templates require source verification, RF acceptance and explicit active subset; no claim that an entire band fits at once.

Fast per-channel enable/disable is an ARM processing mask, distinct from hardware plan membership and UI visibility. Drain and validate all DMA pages; disabled routes stop selected-channel ARM SQL, decode, live publication, new recording/IQ capture. Keep historical archive, end open work explicitly and re-enable with clean route-scoped state; other routes and FPGA/LO/DMA epoch unaffected. This does not free a hardware slot. Full removal or a plan swap uses the stopped explicit activation transaction, new epoch and last-known-good rollback. Save named profiles and active selection on a verified persistent filesystem only in flash deployment, not by modifying firmware or bootloader.

## HAM catalog requirements (27.12.2026)

Include terrestrial repeater channel **pairs** as two separate receive-only physical entries, marked repeater input (uplink) / output (downlink), common pair identifier, offset, regional family and analog/digital capability. Preserve the full documented frequency grid, not just locally listed active repeaters or outputs; actual operating repeaters may be separately imported/selected. Prefer the Russia/Region 1 profile, with other national variants separately labelled. Do not mix nationally incompatible channel uses or assume presence of a station.

- 2 m: 600 kHz shift; include conventional R0–R7 (145.000–145.175 MHz input, 145.600–145.775 MHz output, 25 kHz) and all documented 12.5 kHz centres in the applicable repeater subbands, including verified regional edge extensions. Common FM simplex entries include 145.500 and 145.550 MHz; a useful initial Standard/30 candidate is 8 classic pairs (16 slots) plus 14 consecutive monitor entries from 145.250 through 145.575 MHz on 25 kHz spacing (operator choice; 145.575 is at the repeater-output segment boundary and must not be labelled an unconditionally simplex allocation). Label mixed/digital usage accurately (e.g. 145.375 is the IARU digital voice calling channel); no digital-voice decode is implied.
- 70 cm: include both 1.6 MHz and 7.6 MHz repeater shift families used in Russia; Region 1 also has national/other shift variants, including 2 MHz and reversed/national pairs, which belong in separately labelled subcatalogues. Common simplex: 433.400–433.575 MHz (25 kHz), including 433.500 MHz; label 433.400 image-mode and 433.450 digital voice calling. The full catalog is larger than 30 slots, so offer editable named active subsets organised by shift family with paired input/output selection. Never silently omit the other frequencies from the catalogue or switch among them during reception.
- Validate exact regional centre frequencies against current sources before publishing a ready-to-activate catalogue. The full 12.5 kHz grid cannot all be received simultaneously by the current Standard/30 25 kHz raster; keep entries visible and mark structural incompatibilities until a finer-grid mode is developed. Neither repeater input nor output is a PMW transmit setting. No repeaters are activated or controlled.

Sources: [IARU Region 1 band-planning page](https://www.iaru-r1.org/about-us/committees-and-working-groups/vhf-uhf-shf-committee-c5/vhf-up-bandplanning/), [VHF Handbook v10.02, §§7.4, 7.5 and 8.4](https://www.iaru-r1.org/wp-content/uploads/2024/11/VHF_Handbook_V10_02.pdf), [SRR regional FM simplex examples](https://r7r.srr.ru/2024/02/21/%D1%87%D0%B5%D0%BC%D0%BF%D0%B8%D0%BE%D0%BD%D0%B0%D1%82-%D0%B3%D0%BE%D1%80%D0%BE%D0%B4%D0%B0-%D1%81%D0%B5%D0%B2%D0%B0%D1%81%D1%82%D0%BE%D0%BF%D0%BE%D0%BB%D1%8F-%D0%BF%D0%BE-%D1%80%D0%B0%D0%B4%D0%B8%D0%BE%D1%81%D0%B2%D1%8F%D0%B7%D0%B8-%D0%BD%D0%B0-%D1%83%D0%BA%D0%B2-2024/), [SRR historical regulatory reference for Russian 0.6/1.6/7.6 MHz repeater families](https://srr.ru/wp-content/uploads/2015/11/spravochnik.pdf#page=104) (recheck current national allocations before release). Requirements only; no runtime preset or RF qualification in this commit.

Default active HAM presets: reserve slots for complete repeater pairs first. When capacity remains, fill it to the active hardware limit with a contiguous compatible NFM simplex segment around the most commonly used calling/direct frequencies, rather than scattered arbitrary channels. For the 2 m classic preset, the 16 paired slots + 14 consecutive 25 kHz monitor slots (145.250–145.575 MHz) provide exactly 30 entries. For 70 cm, if all repeater pairs cannot fit, provide explicitly named family/segment presets and preserve pair membership, not automatic truncation/rotation; fill any remaining slots in each preset with the contiguous commonly used simplex segment. Reject impossible combinations and never synthesize an unverified frequency just to fill a slot.
