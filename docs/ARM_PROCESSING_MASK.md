# Per-route ARM processing (temporary mask)

The main channel card switch changes processing only, not the physical plan,
LO, route numbering, DMA epoch, or configured FPGA capacity. The mask is
volatile and scoped to the current receiver boot/plan. On restart it clears;
old archive events and AIS contacts remain historical. Both voice and digital
routes can be disabled. User can re-enable without restarting receiver.

Only the native PMD1 ingest path exposes the control. POST /api/v1/processing
requires exact listener Host and Origin, X-PMW-Settings: 1, JSON body with
frequency_hz, enabled, plan_id, boot_id; stale boot/plan rejected. Machine port
stays read-only. One command is queued and acknowledged at a native page
boundary, not executed from HTTP. Receiver health contains the authoritative
processing availability/disabled_hz/revision/plan_id/boot_id. It is not a
permanent preference. No writes to flash.

Primary native PMD1 ingest always reads/validates/counts full transport.
Disabled PCM/metric callbacks skip Python FM SQL/events/live fanout. Existing
digital IQ count is a transport counter, not a decoded-sample count.
The native AIS companion adds an ABI1-compatible capability symbol
pmw_ais_set_enabled, maintaining every route's IQ ordinal and shared parser
while skipping disabled selected-channel decoding. An older executable
without this symbol refuses AIS-route switching; other switches remain usable.
A per-route clean reset does not clear other routes' states. On re-enable,
skip first batched PCM callback (may contain old buffered partial PCM, <=40ms),
or first AIS IQ record (32 samples, 0.64 ms) to prevent cross-boundary stale data.
This deliberate loss of unreported acquisition is not DMA loss.

An existing open event ends with operator_disabled, complete valid PCM prefix,
no synthetic GAP, no squelch tail trim. Selected live subscribers receive
disabled state and stop; archive playback retained; other routes continue.
Capture on disabled selected digital route is finalized as an explicitly
incomplete operator_disabled_route capture with retained valid prefix. The
current capture implementation binds 1–2 routes in one operation, so the entire
capture stops if either selected route is disabled. Active IQ capture is a
separate admin operation that restarts the receiver; this clears the temporary
mask as for any new epoch.

Tests: native AIS host suite (including other-route parity and disable/re-enable
while conserving ordinal), native page callback integration with real native
FM SQL when built, secure control HTTP, archive preservation, browser UI.
ARM companion rebuilt using GCC 12.2 and target libm from the exact Live
Scheduler RAM FIT; ELF32 hard-float, all required GLIBC versions 2.4.
Physical Pluto verification and ARM actual DMA replay remain required.

Startup gate remains closed for the remainder of an unfinished physical settling interval even if the route is toggled. Regression added. Exact ARM ELF QEMU 7.2.22 Cortex-A9 replay of the retained real 180 s two-channel capture (9 M complex samples per channel): previous 18 CRC frames (9+9), new ordered payload/length/route identity SHA256 `6b997b70cb748ceb9f4b6f7e76f1fc6e339de95dc8ee8f00ebd2f1d00a22625a`; all detected before finish. With either AIS route disabled, the other nine frames remain identical. QEMU Debian armhf userland; not physical timing.
