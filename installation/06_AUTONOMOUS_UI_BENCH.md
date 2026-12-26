# Autonomous Pluto UI bench

> Актуально 26.12.2026: Ниже — историческая инструкция исходного стенда; актуальный образ включает отдельные UI/admin, SQL, live, IQ ZIP, карту и синхронизацию UTC. См. 08. [Текущий статус](../docs/AREA06_FULL_BENCH.md).

Use the shared receiver HTTP service; no desktop inbox on the Pluto.

## Preconditions
- Verify Python >=3.10 with sqlite3 on the device. Stock firmware may not include it.
- Use a dedicated writable external storage mount, verify free space; never use root flash for sustained audio.
- Do not flash or change boot configuration during this bench.
- Default listeners are loopback. Use an SSH tunnel or explicitly bind the receiver service UI to the trusted USB interface using --ui-bind. No authentication is implemented yet.

## Read-only UI bench
After copying pmw, protocol, config and tools to a temporary directory, start from that directory:
```sh
python3 -m pmw.receiver_http --db /mnt/pmw-test/ring.sqlite --quota-bytes 16000000 --physical-limit 64000000 --reserve-bytes 16000000
```
Replace /mnt/pmw-test with a verified writable external mount. Values are example budgets, not verified hardware capacity. SQLite page limit bounds the main database; WAL and one in-flight write can exceed the aggregate threshold. A separate filesystem quota is required for a strict total ceiling.

On a PC use SSH forwarding of port 8090, then:
```sh
python tools/pluto_ui_probe.py --url http://127.0.0.1:8090 --clients 2 --seconds 60
```
Repeat with 1 and 4 clients. Record median/p95 latency, HTTP errors, receiver process CPU (100% = one core), RSS, available system RAM, archive and WAL sizes. Run from PC to avoid charging probe CPU to Pluto.

## Acceptance
Compare empty and populated ring, ongoing reception, archive replay and simultaneous clients. Verify no acquisition errors, unexpected losses or stale state. Probe measures HTTP only; it does not prove sound output, RF or DMA throughput. Actual audio/RF stress requires the separately validated adapter and hardware. Do not mark hardware acceptance from host CI.
