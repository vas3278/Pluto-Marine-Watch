# PMW radio events v1

> В следующей source-only версии очистка архива на границе страницы меняет archive ID и сохраняет cursor monotonic; активный event после clear получает новый ID без старого pre-roll. Архивные клиенты переподключаются, live RX и IQ не прерываются.


> Актуально 26.12.2026: Для Area06 архив использует boot-scoped monotonic anchors и отображаемое приблизительное местное время. AIS UTC ручной выбор, не меняет неизменяемые protocol headers; неизвестное UTC остаётся неизвестным. [Текущий статус](../docs/AREA06_FULL_BENCH.md).
Draft wire contract. HTTP stream uses binary frames: ASCII PMW1 (4 bytes), unsigned big-endian uint32 JSON header length, uint32 payload length, UTF-8 JSON header, binary payload. Limits: header 16384 bytes, payload 1048576 bytes. Reject invalid lengths before allocation.
Header: protocol_version=1, device_id, boot_id, event_id, sequence (nonnegative integer), type (EVENT_START, AUDIO, DATA, EVENT_END, GAP), frequency_hz, channel, modulation, monotonic_sample_index, start_utc, clock_synchronized. UTC nullable when unknown. AUDIO: codec pcm_s16le or opus, sample_rate_hz, channels=1; Opus packet framing to be finalized. DATA: format, integrity_valid. END: end_utc, duration_ms, dropped_samples, signal_dbfs, noise_dbfs, snr_db, clipping. GAP: missing sequence range or sample count. Each frame includes payload_crc32 (IEEE CRC32 unsigned integer). No authentication implied by CRC.
Sequence starts at zero per event; deduplicate by device_id, boot_id, event_id, sequence. ACK only after durable consumer storage; resume by server-issued cursor, expired cursor explicitly reports loss. Slow consumers must not block RX. PCM is baseline interoperable format. Transport authentication and authorization required on deployed networks.

## Plan-scoped routing metadata

For Standard 04 receiver-generated audio, `channel` may be the legacy numeric
dense route ID. It is scoped to the plan and recording boot; it is never a
stable marine channel label. `frequency_hz` remains the captured RF identity.
A producer may add `channel_label` (the label at acquisition) and `plan_id`
(the compiled plan identity); these are optional PMW1 metadata and do not
change the frame format. New archive views should prefer the captured label
and must not overwrite older labels using a new active plan. Legacy records
without these fields remain playable by frequency.

**Необязательные метки копии для прослушивания (FM SQL ABI3):** `EVENT_START.playback_trim_max_samples` (0…7680 при 16 kHz), `EVENT_END.playback_trim_tail_samples` (0…max). Учитываются только при целостной завершённой записи (`reason=squelch`), непрерывном шумовом суффиксе и валидной отметке начала; при gap/stop/невалидной метке не удалять отсчёты. Raw AUDIO, sample_count, duration, курсоры, CRC и экспорт обычного WAV не меняются. Потоковый player удерживает ограниченный хвост только для новых записей, чтобы применить подтверждённую терминальную метку без ретроспективного обрезания уже воспроизведённых отсчётов.
