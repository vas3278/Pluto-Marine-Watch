"""Generate a selected-bin mask from a channel plan; candidate plans require opt-in."""
import argparse
import json
from pathlib import Path

def compile_plan(plan, *, allow_candidate=False):
    if plan.get("status") != "verified" and not allow_candidate:
        raise ValueError("Unverified channel plan")
    n, fs, lo, hop = (plan[k] for k in ("fft_size", "sample_rate_hz", "lo_hz", "hop"))
    if any(type(x) is not int or x <= 0 for x in (n, fs, lo, hop)):
        raise ValueError("Invalid profile")
    if n & (n-1) or fs % n or n % hop:
        raise ValueError("Invalid FFT grid or hop")
    spacing = fs // n
    mask = bytearray((n+7)//8)
    routes = []
    seen = set()
    for channel in plan["channels"]:
        f = channel["frequency_hz"]
        if type(f) is not int or f in seen:
            raise ValueError("Invalid or duplicate frequency")
        k, rem = divmod(f-lo, spacing)
        if rem or not -n//2 <= k < n//2:
            raise ValueError("Frequency outside FFT grid")
        b = k % n
        if channel.get("fft_bin", b) != b:
            raise ValueError("Stored bin mismatch")
        seen.add(f)
        mask[b//8] |= 1 << (b%8)
        routes.append(dict(channel, fft_bin=b))
    return {"fft_size": n, "spacing_hz": spacing, "mask_hex": mask.hex(),
            "routes": sorted(routes, key=lambda x: x["fft_bin"])}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--allow-candidate", action="store_true")
    args = parser.parse_args()
    print(json.dumps(compile_plan(json.loads(args.plan.read_text()), allow_candidate=args.allow_candidate), indent=2))

if __name__ == "__main__":
    main()
