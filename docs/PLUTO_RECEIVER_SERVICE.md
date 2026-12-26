# Autonomous Pluto receiver service

> Следующая source-only версия: guard 2 с только physical voice PCM, SQL restored from RAM; live archive clear в sync owner на границе PMD1 при низкой очереди, private authenticated localhost control, ordinary machine API read-only. Глубокая очистка в одной SQLite транзакции с коротким busy/progress budget; новый epoch архива, без нового FPGA epoch.


> Актуально 26.12.2026: Текущий RAM-стенд: 30, native queue, independent admin, local IQ ZIP, opциональный CRC AIS, ручная позиция и UTC. DSC и PMW1 persistent digital DATA остаются требованиями, не заявлены реализованными. Machine port read-only localhost, UI/admin USB only; аутентификация для общего LAN остаётся требованием. [Текущий статус](../docs/AREA06_FULL_BENCH.md).

Status: design contract, with Area06/30 implementation; sustained physical qualification pending.

## Ownership
FPGA performs channelization, voice DSP and signal metrics. Pluto ARM owns the receiver service, configuration, local browser UI, pre-roll and bounded archive. Pluto ARM also owns AIS and VHF DSC demodulation/decoding and local digital-message logging. External consumers own ASR, translation, navigation fusion and long-term retention. The receiver continues to record when no client is connected. No TX functionality.

## Local digital reception

- AIS1 161975000 Hz and AIS2 162025000 Hz: continuous parallel GMSK reception, 9600 bit/s, synchronization, NRZI/HDLC bit handling, bit unstuffing, FCS validation, message parsing and optional AIVDM export.
- VHF DSC channel 70 at 156525000 Hz: continuous 1200 bit/s FSK reception, symbol recovery, ten-bit character validation, time-diversity recovery, error-check verification and message parsing. Preserve distress, urgency, safety and routine categories, MMSI, position/time when present and original symbols.
- Route selected digital channel IQ before voice-specific clipping, resampling or squelch. Digital decoding must not depend on voice squelch. Start with ARM software decoders at 50 ksample/s per channel; move measured bottlenecks into FPGA if necessary.
- Three complex int16 streams at 50 ksample/s require 600000 bytes/s excluding transport overhead. Preserve adequate precision and explicitly define fixed-point scaling before reducing 24-bit PFB output.
- Archive validated digital messages as PMW1 DATA records, including frequency, receiver time, raw payload, integrity status and parsed fields. Keep invalid frames as bounded diagnostics, not confirmed alerts.
- Local UI includes AIS target list and DSC call log. Online and replay consumers use the same persistent cursor. Receiver is RX-only and is not certified GMDSS safety equipment.
- Test against independently sourced valid and corrupt AIS/DSC vectors, frequency offset, noise, adjacent-channel interference, gaps and overlapping AIS bursts. No hardware decoding claim before RF acceptance.

## Local user interface
Serve static HTML/CSS/JS and a versioned HTTP API from Pluto, independently of the external PMW server. Show device identity, boot identity, RF profile, receiver health, dropped samples, storage capacity, clock state, per-frequency activity, power, last reception, and decoder status. Allow channel filtering, live audio, archive browsing/playback/download, recording/squelch settings and supported profile selection. Configuration changes require authenticated control, validation and explicit operator action; never silently interrupt Marine reception. The initial prototype binds loopback. Standard exposes the configured active set (at most 36 physical frequencies) separately from the full 93-frequency candidate catalog. The browser may validate/export a proposed plan; this is not a write to the running receiver, RF hardware or archive. Start/restart with an explicit plan file only through the documented bench path.

## Archive
Continuous PCM 16 kHz mono s16le enters per-channel RAM pre-roll (default 1 s, up to 1.152 MB of sample bytes for 36 voice channels, excluding runtime overhead). Retain event audio only, including pre-roll and hang. Store complete PMW1 records in append-only logical order, with persistent strictly increasing cursor, device/boot/event identity, sequence, channel/frequency, sample index, UTC if synchronized, CRC and gap reporting. Split long recordings into bounded segments. Preserve channel indexes and event indexes. Evict oldest completed segments globally when quota or retention time is exceeded; never silently overwrite an active event. Enforce hard bounds even for long active events, and report gaps on forced loss. Archive reads must not stall RX. Separate persistent archive from volatile pre-roll; do not assume RAM or root flash is suitable for durable recordings. Default deployment target: explicitly configured writable external storage, no automatic writes to internal flash. Prototype quota measures encoded record bytes, not actual filesystem use; production must account for database/filesystem overhead and free-space reserve.

## API contract
- GET /api/v1/health: receiver state, boot, clock, archive bounds and loss counters.
- GET /api/v1/channels: configured frequencies and latest activity/metrics. Never use the full candidate catalog as the active route list.
- UI only: GET /api/v1/plans/current for the configured plan, GET /api/v1/plans/catalog for candidates and factory priorities, POST /api/v1/plans/validate for a bounded Standard preview and exportable plan request. Validation does not stage or apply anything; physical activation is not implied. The dedicated machine listener does not provide plan editing or preview.
- GET /api/v1/log?after=CURSOR&limit=N: ordered retained records, channel metadata; explicit 410 if cursor expired.
- GET /api/v1/stream?after=CURSOR: live tail of the same durable log, with replay before tail; PMW1 binary frames with receiver cursor in header. Bounded per-client buffering, disconnect stalled clients; no impact on RX.
- GET /api/v1/events?frequency_hz=F: event summaries for archive browser.
- GET /api/v1/events/{id}/audio.wav: PCM playback, only for complete or explicitly identified partial recordings.
A voice event keeps its captured frequency and optionally its channel label and plan ID. The dense route ID has meaning only within that plan/epoch; a later plan switch cannot rename older archive entries. Consumers persist cursor only after durable processing, deduplicate by device/boot/event/sequence, and report loss when retention overtakes their cursor. No client ACK pins the ring. Authentication and authorization required before non-loopback deployment; TLS or trusted authenticated gateway.

## Staging
1. Implement bounded local log and HTTP replay/tail primitives; test eviction, restart, cursor expiry, filtering, concurrency, malformed input.
2. Connect PCM/event DMA to per-channel pre-roll and event assembly; batch PCM (10–100 ms), avoid per-sample HTTP/SQLite writes.
3. Build channel dashboard, archive browser, playback and controlled configuration.
4. Implement external consumer with durable cursor and reconnection.
5. Cross-compile/measure CPU, RAM, USB/network, storage write amplification, power-loss behavior and RF performance on original Pluto. Python prototype is a contract/reference, not proof Python is installed or fits production Pluto firmware. Prefer a small native daemon if measurements require it.

## Desktop machine feed
Use a separate machine HTTP listener and durable PMW1 event stream, independent of browser listening. See [desktop situation center](DESKTOP_SITUATION_CENTER.md).
