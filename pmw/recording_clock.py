"""Approximate local recording time from one kernel boot's elapsed clock.

No RTC, NTP or browser clock is asserted to be authoritative UTC.  Only
live character-device ingest records observations; replays retain unknown.
"""
from pathlib import Path
import time
import uuid

def _boot():
    try:
        return uuid.UUID(Path("/proc/sys/kernel/random/boot_id").read_text().strip()).hex
    except (OSError, ValueError):
        return None

CLOCK_BOOT = _boot()
def clock_sample():
    if CLOCK_BOOT is None or not hasattr(time, "CLOCK_BOOTTIME"):
        return None
    try:
        stamp=time.clock_gettime_ns(time.CLOCK_BOOTTIME)//1_000_000
    except OSError:
        return None
    return dict(clock_boot_id=CLOCK_BOOT,monotonic_ms=stamp)

def recording_stamp(preroll_samples):
    anchor=clock_sample()
    if anchor is None:
        return {}
    start=anchor["monotonic_ms"]-preroll_samples*1000//16000
    if start<0:
        return {}
    return dict(clock_boot_id=anchor["clock_boot_id"], recording_monotonic_ms=start,
                recording_clock="approximate_ingest")

def recorded_fields(first):
    boot=first.get("clock_boot_id")
    stamp=first.get("recording_monotonic_ms")
    if (first.get("type")=="EVENT_START" and first.get("recording_clock")=="approximate_ingest"
            and isinstance(boot,str) and len(boot)==32 and all(c in "0123456789abcdef" for c in boot)
            and type(stamp) is int and 0<=stamp<2**53):
        return dict(clock_boot_id=boot,recording_monotonic_ms=stamp,recording_clock="approximate_ingest")
    return {}
