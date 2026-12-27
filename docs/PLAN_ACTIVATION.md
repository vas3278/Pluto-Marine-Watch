# Plan activation: stopped, explicit, epoch-bound

> Актуально 26.12.2026: Текущий профиль Standard/30: 1–30 маршрутов, заводские 24+6. Веб-редактор не активирует аппаратный план на лету; staging при остановленном RX. [Текущий статус](../docs/AREA06_FULL_BENCH.md).

Standard 04 keeps the 93-frequency candidate catalog separate from its active
plan. Compile and validate an explicit set of 1–36 distinct frequencies,
including digital routes, using the shared generator. A change of route
assignment does not require a new Standard bitstream; a change of LO also
requires compatible and verified RF control. Neither plan preview nor reading
the catalog may reconfigure the radio. Compact is outside this iteration. The embedded browser can select, validate
and export a plan. A successful preview is not hardware approval and cannot
replace the running map. Restarting with an explicit exported request and
verified external RF setup remains an operator-controlled bench operation.

Activation contract:
1. Require an explicit operator action, compatible firmware and hardware
   profile, and an understood RF configuration. Do not claim measured
   hardware capability based on compiler success.
2. Stop admission, drain confirmed results, mark an uncertain tail as GAP and
   stop/terminate DMA. Hold datapath reset before programming. Do not carry any
   partial page or channel DSP state across epochs.
3. Write the staged route map, commit it while stopped and read back the count,
   kinds and FFT bins. Reject invalid, incomplete or mismatched transactions.
   Match the ARM decoder to the verified active plan, not to the full catalog.
4. Apply/verify RF settings where supported, arm DMA and start a new epoch.
   On failure remain stopped or restore a verified known-good plan in a fresh
   epoch. Never auto-flash. Do not treat a development register/driver path as
   field-safe hot reconfiguration.

The factory catalog and a saved last-known-good plan are separate concepts.
Persisting that plan, power-loss handling, UI and physical recovery remain
separate acceptance work unless individually verified. No changes to normal
receiver operation on failed preview. No archive deletion.

See [epoch control](../protocol/EPOCH_CONTROL.md), [Standard plans](UNIVERSAL_PLANS.md)
and the [dynamic FFT route path](DYNAMIC_FFT_ROUTES.md).

## Operator UX requirements 27.12.2026

A ready-plan selector and catalogue/grid editor prepare and validate a named draft. Applying a different plan or removing an active physical frequency is an explicit stopped transaction, including RX-only RF retune/readback if the LO changes, route map verification, a new epoch and last-known-good rollback. Existing archive records retain their physical frequency/plan provenance; never clear them on plan change. Saving a draft or changing a display filter must not start this transaction. Persist only validated named settings and last successful plan in a verified separate filesystem with atomic replacement; RAM test mode must not touch flash.

A separate fast ARM processing switch on each channel card leaves hardware membership, LO, DMA and epoch intact; it does not free an FPGA route. Keep transport validation and other routes intact, finish the disabled route's open event/capture explicitly, discard disabled route work before costly downstream processing, and resume with clean per-route state. Mark intentional operator-disable separately from packet loss. It is not a substitute for plan activation. Neither UX is currently implemented in the running RAM image.
