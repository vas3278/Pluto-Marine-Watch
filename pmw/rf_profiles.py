"""Marine receiver profiles. Compact is experimental until RF acceptance."""
from copy import deepcopy
from pmw.channel_plan import compile_plan

PROFILES = {
    "standard": (12800000, 512, 256, 16),
    "compact": (6400000, 256, 128, 16),
    "extended": (25600000, 1024, 512, 16),
}

def configure(plan, profile="standard", *, allow_candidate=False):
    fs, n, hop, taps = PROFILES[profile]
    p = deepcopy(plan)
    p.update(sample_rate_hz=fs, fft_size=n, hop=hop)
    if profile == "extended":
        p["lo_hz"] = 153200000
    for channel in p["channels"]:
        channel.pop("fft_bin", None)
    result = compile_plan(p, allow_candidate=allow_candidate)
    result.update(profile=profile, sample_rate_hz=fs, lo_hz=p["lo_hz"],
                  hop=hop, taps_per_bin=taps, cutoff_hz=10500,
                  kaiser_beta=8, experimental=profile != "standard")
    return result
