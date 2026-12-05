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
