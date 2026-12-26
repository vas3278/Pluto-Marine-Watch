# Desktop situation center and dedicated machine transport

> Следующая source-only версия: 0,5/1/2/5/10/20 NM + Auto по крайним свежим координатам с гистерезисом, сохранение последней шкалы при временном отсутствии данных. Смена archive ID сбрасывает старую очередь архивного воспроизведения, не прямой эфир.


> Актуально 26.12.2026: Текущий embedded экран Area06/30: 24 voice + 6 digital, 93-каталог отдельно. Прямой live PCM, журнал сохраняет строки при 503, общий/индивидуальный SQL, ручная позиция и карта AIS; старые 36-route расчёты ниже — проектная оценка. CPA/TCPA, ASR и внешняя долговременная агрегация не подтверждены. [Текущий статус](../docs/AREA06_FULL_BENCH.md).

Windows and Linux are first-class targets. Pluto remains autonomous; desktop disconnection must not interrupt RX, digital decoding or recording.

## Separate interfaces
Keep the human browser UI and listening stream independent from machine ingestion. Use a dedicated machine HTTP listener/port, persistent binary PMW1 framing over TCP, bounded batches and client limits. No JSON base64 audio. Support live event audio, validated AIS/DSC DATA, GAP and event metadata in one ordered durable cursor space. An optional full continuous PCM diagnostic stream is separate from the event stream and cannot consume the archive cursor. No client acknowledgment may pin the receiver ring. Reconnect from last durably committed cursor; expired cursors report loss explicitly. Namespace cursors by persistent receiver/archive identity, and event deduplication by device/boot/event/sequence. Authentication, TLS or a trusted authenticated gateway required before network exposure. Separate port does not guarantee independent physical bandwidth.

## Throughput
One Standard 04 receiver has at most 36 active frequencies: 36 × 16,000 × 2 = 1,152,000 bytes/s (9.216 Mbit/s) if every active route is voice, before framing. The 93-frequency desktop catalog is a search/reference list, not proof a receiver is listening to 93 channels. Historical or off-catalog events remain accessible and keep their acquisition metadata. Event-only average scales with occupancy. Batch 20-100 ms per channel; benchmark burst throughput, latency, CPU, memory, USB/network and archive contention on the 2018 Pluto. Initial acceptance target >= 6 MB/s on host synthetic transport, not a measured Pluto capability. Digital IQ stays local by default. Archive fallback uses the same event records and cursor.

## Desktop pipeline
1. Receiver adapters: independently reconnect to each configured Pluto; validate framing, CRC, cursor ordering and receiver identity.
2. Durable local inbox: atomically persist record and cursor, deduplicate, explicit gaps; bounded disk policy and independent downstream checkpoints.
3. Event assembly: reconstruct audio, preserve timestamps and channel, distinguish partial events.
4. ASR worker: pluggable local model (e.g. Whisper-compatible) or explicitly configured external service. Incremental partial text and final transcript, language/confidence when supported, original text separate from translation. GPU optional, CPU fallback, bounded concurrency and queue; no silent audio loss.
5. AIS/DSC: ingest raw validated digital messages and locally decoded fields from Pluto. Desktop can independently parse raw messages, merge AIS static/dynamic reports by MMSI with freshness and source, deduplicate multi-receiver observations, retain DSC calls. Do not invent associations between voice and MMSI.
6. Unified situation view: own position/heading when available, offline-capable chart/map, AIS target tracks, DSC event list, chronological voice transcripts, audio replay, pinned channel monitor, receiver health, clock synchronization and loss warnings. CPA/TCPA only with valid own and target navigation data. Explicitly label uncertain associations and distress reception; not certified navigation/GMDSS equipment.

## Delivery order
Dedicated read-only machine endpoint and portable durable consumer; listening-first desktop UI, synthetic audio bench, throughput/reconnect tests; actual hardware bench acceptance; only then ASR and translation. AIS/DSC work remains separately tracked. Preserve current browser pin and listening behavior.

## Responsive situation center layout
Desktop and landscape tablet: horizontal multi-pane workspace, not a vertically stacked dashboard. Default three columns: compact receiver/channel monitor and listening controls (about 20%), central AIS map (about 50%), chronological voice/DSC/AIS event log (about 30%). Adjustable splitters, independently scrollable side panels, persistent user pane widths, collapsible receiver pane and expandable map/log. Map and event log remain simultaneously visible whenever usable viewport permits. A compact global status bar shows receiver connectivity, transport loss, ASR status and archive capacity. Portrait/narrow viewports use stacked or tabbed zones with sticky listening controls. Adapt by available viewport width and orientation, not user-agent/device labels. Preserve pin order and audio selection across layout changes. No actual chart coordinates or messages are implied by mockups. Test landscape tablet, desktop and narrow smartphone layouts, keyboard and touch interactions.

Own vessel: use a distinct map symbol without permanent text label (no 'OWN SHIP'). Show identity and navigation details only on selection or in the information panel. Do not display a fabricated own-vessel position when navigation data is unavailable.


## Two workspace modes: Marine and Geek

The desktop application has two interchangeable presentation modes over the same receiver, durable inbox, event assembly, ASR and navigation state. Switching modes must never restart acquisition, disconnect machine transport, clear the event log or stop audio.

- Marine: default three-pane horizontal layout (20/50/30), with compact receiver/channel monitor, map and chronological event log. Adjustable splitters; narrow portrait screens use stacked/tabbed panes. Preserve own-vessel symbol without permanent text.
- Geek (Гиковский): a freely configurable workspace. Independent widgets can be added, removed, moved, resized, minimized and restored. Initial widgets: receiver/channel monitor, map, event log, audio player, AIS targets, DSC calls, signal metrics and receiver diagnostics. Spectrum/waterfall, IQ diagnostics and other DSP widgets are available only when the corresponding data source is implemented; unavailable feeds must be explicitly indicated, not simulated as real data.
- Use a shared widget registry, stable widget IDs and one shared state/transport layer; the Marine layout is a preset, not a second application.
- Persist Marine splitter settings and Geek layout independently, including widget placement, dimensions, visibility and widget-specific filters. Provide reset-to-default, named workspace presets and versioned layout import/export. Never overwrite the custom layout simply by returning to Marine.
- Provide a visible Marine/Geek switch in the top bar. Switching does not reset pinned channels, audio selection, selected target or active event filters. Geek supports drag/resize with keyboard-accessible alternatives; clamp restored positions to the available viewport. On a narrow display use a usable stacked/tabbed fallback without destroying the saved desktop layout.
- Initial implementation: dependency-free HTML/CSS/JS with movable/resizable panels; defer selection of a third-party docking framework until a concrete need is measured. Exact placement defaults and snapping behavior are implementation choices, not fixed user requirements.
- Acceptance: rearrange several panels, reload, switch Marine→Geek→Marine→Geek; custom layout remains intact, live ingestion continues, audio is not recreated, no duplicate subscriptions. Test desktop, landscape tablet and portrait fallback. Demo feeds are always explicitly labeled.


## Listening-first milestone (current priority)

ASR and translation are deferred until hardware and bench verification. No ASR packages, model downloads, GPU requirements or recognition workers in this milestone.

- Maintain independent acquisition, durable recording and playback. Manual selection of any configured voice frequency; automatic listening plays one message at a time, queues simultaneous receptions with explicit bounded overflow indication. Do not mix voices by default. Preserve message boundaries and pre-roll; never concatenate unrelated transmissions without indication. Priority/pinned channels configurable, pins sorted manually; explicit distinction between receive priority and listening priority, no RF scan/retune.
- Global playback controls: volume, mute, pause/stop, skip, replay last message, seek archive; clearly distinguish live, delayed queue and archive playback; live return must not silently replay historical messages. Mode/layout switches preserve playback state. Queue overflow or live gap visible.
- Channel list from configured physical-frequency plan, not three hard-coded channels. Display frequency, channel label, modulation, last RX, active state and metrics only when provided. Nonvoice channels cannot be selected as NFM audio. Pin/order/filter settings persist independently of workspace.
- Separate live audio endpoint from durable machine event replay. Use existing receiver live stream on authorized UI endpoint through a local bounded proxy if needed. No arbitrary browser-provided upstream URL. Preserve independent machine ingest; stale live data dropped with explicit gap; no silent mixing of archived messages with live.
- Bench source: deterministic labelled synthetic PCM tones or explicitly supplied test WAV, multiple simultaneous channel events, controlled squelch edges/gaps/stalls/disconnects, no invented real traffic. Verify archive WAV equality and live latency/queue behavior. Test Windows/Linux, narrow/desktop layouts, audio device changes, long sessions, reconnect and loss. Actual RF listening acceptance requires Pluto and calibrated test input.
- Resolve plan discrepancy before hardware: current candidate JSON contains non-NFM AIS_AMRD and ASM routes in addition to AIS1/AIS2/DSC; do not silently classify them as voice or claim 90 voice routes. Document actual route counts and unsupported modes.


## Automatic listening: sequential message queue

User-approved rule: all frequencies continue receiving and recording independently of playback. Play the first new voice transmission live when idle. If another transmission starts before the current playback ends, enqueue its event identity and play it from the beginning of the recorded audio (including available pre-roll). Never mix voices or interrupt the current message automatically. After actual audible completion, wait 2 seconds before starting the next message. This interval also applies between queued messages; new arrivals during the pause join the queue. Use a monotonic playback clock, not the RF end timestamp.

Default order is transmission-start order (EVENT_START arrival/receiver cursor as deterministic fallback within one archive; synchronized timestamps only when comparable across receivers). Pins alone do not reorder the queue. Each transmission is a separate event; multiple transmissions on the same frequency remain distinct. A queued event still being recorded when selected must be played from its beginning with a growing-recording reader, or explicitly wait for completion if growing playback is not yet supported; never jump into its middle or silently skip it. Continue recording during all playback modes. When the queue drains, return to idle/live without replaying old historical events. On entry into auto mode establish a live boundary; explicit archive replay remains separate.

Show the currently audible channel prominently: channel label from the frequency plan (not the dense FPGA index), frequency in MHz, source receiver, LIVE or RECORDING/DELAYED, reception timestamp if known, playback elapsed/duration if known, actual delay, and queue depth. During the 2-second pause show countdown and next channel. Show reception activity independently from playback, including currently receiving but queued channels. Unknown signal/noise/time remain unknown. Queue stores event references rather than unbounded PCM in memory; bound pending references and report overflow, expired archive entries, gaps or playback failures explicitly. No silent loss or duplicate playback after reconnection. Stop/skip/replay are explicit operator actions, not changes to reception.

Acceptance: A received 0–8 s, B 3–9 s, C 5–12 s; ideal audible sequence A 0–8, silence 8–10, B 10–16, silence 16–18, C 18–25 (excluding pre-roll and transport latency). Test arrival during pause, same-channel successive events, an unfinished queued event, disconnect/replay, gap/eviction, queue overflow, manual override and workspace switch. Verify metadata changes atomically with audible selection and actual 2-second silence. ASR remains deferred.
