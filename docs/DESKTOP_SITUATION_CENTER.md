# Desktop situation center and dedicated machine transport

Windows and Linux are first-class targets. Pluto remains autonomous; desktop disconnection must not interrupt RX, digital decoding or recording.

## Separate interfaces
Keep the human browser UI and listening stream independent from machine ingestion. Use a dedicated machine HTTP listener/port, persistent binary PMW1 framing over TCP, bounded batches and client limits. No JSON base64 audio. Support live event audio, validated AIS/DSC DATA, GAP and event metadata in one ordered durable cursor space. An optional full continuous PCM diagnostic stream is separate from the event stream and cannot consume the archive cursor. No client acknowledgment may pin the receiver ring. Reconnect from last durably committed cursor; expired cursors report loss explicitly. Namespace cursors by persistent receiver/archive identity, and event deduplication by device/boot/event/sequence. Authentication, TLS or a trusted authenticated gateway required before network exposure. Separate port does not guarantee independent physical bandwidth.

## Throughput
93 x 16000 x 2 = 2,976,000 bytes/s (23.808 Mbit/s) continuous PCM upper bound, before framing. Event-only average scales with occupancy. Batch 20-100 ms per channel; benchmark burst throughput, latency, CPU, memory, USB/network and archive contention on the 2018 Pluto. Initial acceptance target >= 6 MB/s on host synthetic transport, not a measured Pluto capability. Digital IQ stays local by default. Archive fallback uses the same event records and cursor.

## Desktop pipeline
1. Receiver adapters: independently reconnect to each configured Pluto; validate framing, CRC, cursor ordering and receiver identity.
2. Durable local inbox: atomically persist record and cursor, deduplicate, explicit gaps; bounded disk policy and independent downstream checkpoints.
3. Event assembly: reconstruct audio, preserve timestamps and channel, distinguish partial events.
4. ASR worker: pluggable local model (e.g. Whisper-compatible) or explicitly configured external service. Incremental partial text and final transcript, language/confidence when supported, original text separate from translation. GPU optional, CPU fallback, bounded concurrency and queue; no silent audio loss.
5. AIS/DSC: ingest raw validated digital messages and locally decoded fields from Pluto. Desktop can independently parse raw messages, merge AIS static/dynamic reports by MMSI with freshness and source, deduplicate multi-receiver observations, retain DSC calls. Do not invent associations between voice and MMSI.
6. Unified situation view: own position/heading when available, offline-capable chart/map, AIS target tracks, DSC event list, chronological voice transcripts, audio replay, pinned channel monitor, receiver health, clock synchronization and loss warnings. CPA/TCPA only with valid own and target navigation data. Explicitly label uncertain associations and distress reception; not certified navigation/GMDSS equipment.

## Delivery order
Dedicated read-only machine endpoint and portable durable consumer; synthetic throughput/reconnect tests; ASR adapter and workers; AIS/DSC local decode and desktop aggregation; integrated situation UI; deployment and hardware measurement. Preserve current browser pin and listening behavior.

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
