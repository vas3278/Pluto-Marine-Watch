# Plan activation: staged, explicit, epoch-bound
Default request: config/marine_default.json, generated from the existing
candidate list; regulatory status unchanged. Standalone synthesis generator
and host receiver use the same plan compiler. Custom requests via --plan.
Current masks are elaboration constants, so changing route layout still
requires a matching bitstream; changing only LO also needs actual RF control.
No physical live activation or automatic flash is implemented.

Target firmware: store immutable factory request and last-known-good active
manifest separately from staged user plans. WEB: Plans / New / Import /
Validate / Stage / Activate / Factory marine. Validation shows LO, routes,
bandwidth, DSP and DMA budget, rejection reasons and required FPGA profile.
No changes on preview. Activation requires explicit operator action, matching
measured hardware capability and verified manifest/hash. Stop admission,
drain confirmed records, mark unknown tail GAP, stop DMA, reset epoch, apply
LO and route table, read back settings, arm DMA, start new epoch. If any step
fails, stop and restore last-known-good plan with a new epoch; if rollback
fails, remain stopped. No archive deletion. Power loss during activation
must boot the last committed known-good configuration.
Future route tables in PL: double-buffered bin-to-route ID and kind mapping,
mask, count, plan identity; commit only under reset, readback and CRC.
Use fixed capacity 96 and resource-limited voice/digital allocation;
no assumed dynamic reconfiguration until tests and synthesis pass.
