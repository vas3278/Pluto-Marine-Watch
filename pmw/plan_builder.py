"""Compile frequency requests into an explicit, provisional receiver resource plan.

No implicit retuning, rounding to another frequency, or executable formulas.
A successful compile is structural feasibility, not hardware acceptance.
"""
import argparse
import hashlib
import json
from pathlib import Path
from .rf_profiles import PROFILES

MAX_CHANNELS=96
STANDARD_CHANNELS=36
STANDARD_CAPACITIES=(30,STANDARD_CHANNELS)
ROUTE_CONTROL_ABI=1
CONFIG=Path(__file__).resolve().parents[1]/"config"
VOICE_MODES=frozenset(("NFM","NFM_OR_LR_AIS","REGIONAL_DATA_OR_NFM","VDES_OR_NFM"))
DIGITAL_MODES=frozenset(("AIS","DSC","AIS_AMRD","ASM","IQ"))
# Conservative stock AD9363 range, not extended-tuning assumptions.
RF_MIN,RF_MAX=325_000_000,3_800_000_000
# Marine prototype uses extended tuning; permission is explicit, not verified.
EXTENDED_MIN=70_000_000
GRID=25_000
CORE_HZ=100_000_000

def route_kind(mode):
    if mode in VOICE_MODES: return "voice"
    if mode in DIGITAL_MODES: return "digital"
    raise ValueError(f"unsupported mode: {mode}")

def expand(request):
    channels=[dict(c) for c in request.get("channels",[])]
    for grid in request.get("grids",[]):
        start,step,count=(grid[k] for k in ("start_hz","step_hz","count"))
        if any(type(x) is not int for x in (start,step,count)) or step<=0 or not 1<=count<=MAX_CHANNELS:
            raise ValueError("invalid grid")
        if len(channels)+count>MAX_CHANNELS: raise ValueError("channel limit 96")
        for k in range(count):
            channels.append(dict(channel=f"{grid.get('prefix','CH')}{k+1:02d}",frequency_hz=start+k*step,mode=grid.get("mode","NFM")))
    if not 1<=len(channels)<=MAX_CHANNELS: raise ValueError("channel count must be 1..96")
    seen=set()
    for c in channels:
        f=c.get("frequency_hz")
        if type(f) is not int or f<=0 or f in seen: raise ValueError("invalid or duplicate frequency")
        seen.add(f)
        c.pop("fft_bin",None)
        c["kind"]=route_kind(c.get("mode"))
        c.setdefault("channel",str(f))
    return channels

def check_standard_capacity(profile, capacity):
    if (type(capacity) is not int or capacity not in STANDARD_CAPACITIES
            or (profile!="standard" and capacity!=STANDARD_CHANNELS)):
        raise ValueError("alternate route capacity is supported only by Standard (30 or 36)")


def factory_request(profile="standard", *, config_dir=CONFIG, standard_capacity=STANDARD_CHANNELS):
    """Explicit priority selection over the full ARM marine catalog."""
    check_standard_capacity(profile,standard_capacity)
    full=json.loads((config_dir/"marine_default.json").read_text(encoding="utf-8"))
    if profile!="standard":
        return full
    selection=json.loads((config_dir/"marine_standard_priorities.json").read_text(encoding="utf-8"))
    by_frequency={c["frequency_hz"]:c for c in full["channels"]}
    if len(by_frequency)!=len(full["channels"]):
        raise ValueError("duplicate factory catalog frequency")
    frequencies=selection["priority_frequency_hz"]
    if (len(frequencies)!=STANDARD_CHANNELS or len(set(frequencies))!=len(frequencies)
            or any(type(f) is not int or f not in by_frequency for f in frequencies)):
        raise ValueError("invalid Standard factory priority selection")
    if standard_capacity!=STANDARD_CHANNELS:
        # Keep all digital routes; use the remaining slots for the highest-ranked voice routes.
        digital={f for f in frequencies if route_kind(by_frequency[f]["mode"])=="digital"}
        if len(digital)>standard_capacity: raise ValueError("digital routes exceed factory capacity")
        voice=[f for f in frequencies if f not in digital]
        kept=digital.union(voice[:standard_capacity-len(digital)])
        frequencies=[f for f in frequencies if f in kept]
    return dict(full, channels=[dict(by_frequency[f],priority=i+1)
                                for i,f in enumerate(frequencies)])

def build(request,profile="standard",*,allow_extended_tuning=False,standard_capacity=STANDARD_CHANNELS):
    check_standard_capacity(profile,standard_capacity)
    channels=expand(request)
    if profile not in ("standard","compact"): raise ValueError("profile not implemented by receiver RTL")
    if profile=="standard" and len(channels)>standard_capacity:
        raise ValueError(f"Standard supports at most {standard_capacity} active physical frequencies (voice and digital combined)")
    fs,n,hop,taps=PROFILES[profile]
    low,high=min(c["frequency_hz"] for c in channels),max(c["frequency_hz"] for c in channels)
    rf_min=EXTENDED_MIN if allow_extended_tuning else RF_MIN
    if low-10500<rf_min or high+10500>RF_MAX: raise ValueError("outside declared RF tuning range")
    if any((c["frequency_hz"]-low)%GRID for c in channels):
        raise ValueError("off-grid frequencies require an unimplemented DDC or finer-grid core")
    # Keep one full bin plus filter half-width as a provisional edge guard.
    guard=GRID+10500
    left=max(high-fs//2+guard,rf_min)
    right=min(low+fs//2-guard,RF_MAX)
    lo=request.get("lo_hz")
    if lo is None:
        first=low+((left-low+GRID-1)//GRID)*GRID
        last=low+((right-low)//GRID)*GRID
        if first>last: raise ValueError("span exceeds usable profile bandwidth")
        lo=max(first,min(last,low+((high-low+GRID)//(2*GRID))*GRID))
    if type(lo) is not int or not left<=lo<=right or (lo-low)%GRID:
        raise ValueError("LO incompatible with frequency grid or edge guard")
    for c in channels:
        c["fft_bin"]=((c["frequency_hz"]-lo)//GRID)%n
    routes=sorted(channels,key=lambda c:c["fft_bin"])
    for idx,c in enumerate(routes): c["route_id"]=idx
    voice=sum(c["kind"]=="voice" for c in routes)
    digital=len(routes)-voice
    mask=sum(1<<c["fft_bin"] for c in routes)
    digital_mask=sum(1<<c["fft_bin"] for c in routes if c["kind"]=="digital")
    digital_ids=sum(1<<c["route_id"] for c in routes if c["kind"]=="digital")
    # Every route gets 100 metrics/s; PCM 32 samples/80B, IQ 32/208B.
    payload=voice*40000+digital*325000+len(routes)*3200
    audio_cycles=(27*voice+(2 if voice else 0)) if profile=="standard" else voice*18 # 65 taps, 4 lanes; Standard pipeline drain included
    frame_cycles=CORE_HZ*hop//fs
    if audio_cycles>=frame_cycles: raise ValueError("audio burst exceeds provisional cycle budget")
    result=dict(schema_version=1,status="structural_candidate",profile=profile,
        source_status=request.get("status","user_defined"),lo_hz=lo,sample_rate_hz=fs,fft_size=n,hop=hop,
        taps_per_bin=taps,spacing_hz=GRID,edge_guard_hz=guard,
        extended_tuning_required=low<RF_MIN,channels=len(routes),voice_channels=voice,digital_channels=digital,
        mask_hex=mask.to_bytes(n//8,"little").hex(),digital_mask_hex=digital_mask.to_bytes(n//8,"little").hex(),
        digital_ids_hex=hex(digital_ids),routes=routes,
        metrics=dict(channel_rate_hz=50000,metric_rate_hz=100,frame_cycles=frame_cycles,
            audio_burst_cycles_estimate=audio_cycles,payload_bytes_s=payload,
            dma_bytes_s_ceiling=(payload*8192+8167)//8168),
        hardware_approved=False,activation_ready=False,
        blockers=["FPGA profile/resource and timing signoff pending","DMA throughput and RF passband unmeasured",
                  "runtime plan activation and all-route metrics not implemented"])
    if profile=="standard":
        result.update(hardware_channels=standard_capacity, hardware_iq_channels=standard_capacity,
                      route_control_abi=ROUTE_CONTROL_ABI,
                      blockers=["FPGA profile/resource and timing signoff pending",
                                "DMA throughput and RF passband unmeasured",
                                "bench route programming does not validate RF or approve activation"])
    result["plan_id"]=hashlib.sha256(json.dumps(result,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request",type=Path,nargs="?",help="Plan request; omit for explicit factory selection")
    parser.add_argument("--profile",choices=("standard","compact"),default="standard")
    parser.add_argument("--allow-extended-tuning",action="store_true")
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    request=json.loads(args.request.read_text(encoding="utf-8")) if args.request else factory_request(args.profile)
    result=build(request,args.profile,allow_extended_tuning=args.request is None or args.allow_extended_tuning)
    content=json.dumps(result,indent=2,ensure_ascii=False)+"\n"
    if args.output: args.output.write_text(content,encoding="utf-8")
    else: print(content,end="")

if __name__=="__main__": main()
