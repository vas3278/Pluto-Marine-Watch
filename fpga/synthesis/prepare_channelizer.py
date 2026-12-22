"""Prepare reproducible standalone channelizer synthesis inputs."""
import argparse
import json
import hashlib
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"fpga/reference"))
sys.path.insert(0,str(ROOT))
from export_fir import export
from export_twiddles import export_twiddles
from pmw.plan_builder import build, factory_request, STANDARD_CAPACITIES, STANDARD_CHANNELS
from resampler import AudioResampler
import numpy as np

def write_fir_groups(directory):
    """Pack aligned groups of eight from the canonical tap-major scalar FIR."""
    words=[int(word,16) for word in (directory/"fir.mem").read_text(encoding="ascii").split()]
    if len(words) not in (4096,8192) or any(not 0<=word<=0xffff for word in words):
        raise ValueError("invalid canonical FIR coefficients")
    rows=[sum(words[base+lane]<<(16*lane) for lane in range(8))
          for base in range(0,len(words),8)]
    (directory/"fir_groups.mem").write_bytes("".join(f"{row:032x}\n" for row in rows).encode("ascii"))

def write_audio_groups(directory):
    """Derive 8x32 packed 64-bit rows from the canonical 8x65 scalar file."""
    words=[int(word,16) for word in (directory/"audio.mem").read_text(encoding="ascii").split()]
    if len(words)!=520 or any(not 0<=word<=0xffff for word in words):
        raise ValueError("invalid canonical audio coefficients")
    rows=[]
    for phase in range(8):
        taps=words[phase*65:(phase+1)*65]+[0]*63
        rows.extend(sum(taps[base+lane]<<(16*lane) for lane in range(4))
                    for base in range(0,128,4))
    (directory/"audio_groups.mem").write_bytes("".join(f"{row:016x}\n" for row in rows).encode("ascii"))

def fingerprint(config, directory):
    """Static profile identity, or immutable geometry for runtime-routing Standard."""
    dynamic=config.get("route_control_abi") is not None
    hardware_keys=("profile","sample_rate_hz","fft_size","hop","taps_per_bin","spacing_hz",
                   "hardware_channels","hardware_iq_channels","route_control_abi")
    identity={k:config[k] for k in hardware_keys} if dynamic else config
    manifest={"abi":2 if dynamic else 1,"config":identity,"coefficients":{
        name:hashlib.sha256((directory/name).read_bytes()).hexdigest()
        for name in ("fir.mem","twiddle.mem","audio.mem")}}
    digest=hashlib.sha256(json.dumps(manifest,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")).hexdigest()
    return digest,int(digest[:8],16)

def prepare(directory, profile, plan_path=None, allow_extended_tuning=False, *, standard_capacity=STANDARD_CHANNELS):
    directory=Path(directory).resolve()
    directory.mkdir(parents=True,exist_ok=True)
    default=plan_path is None
    plan=factory_request(profile,standard_capacity=standard_capacity) if default else json.loads(Path(plan_path).read_text(encoding="utf-8"))
    config=build(plan,profile,allow_extended_tuning=default or allow_extended_tuning,standard_capacity=standard_capacity)
    n=config["fft_size"]
    metadata=export(directory,n)
    export_twiddles(directory/"twiddle.mem",n)
    mask=int.from_bytes(bytes.fromhex(config["mask_hex"]),"little")
    (directory/"profile.vh").write_text(
        f"localparam integer N={n}, SHIFT={metadata['phase_shift']};\n"
        f"localparam [N-1:0] MASK={n}'h{mask:x};\n")
    routes=config["routes"]
    digital=[(idx,c) for idx,c in enumerate(routes) if c["kind"]=="digital"]
    digital_mask=sum(1<<c["fft_bin"] for idx,c in digital)
    digital_ids=sum(1<<idx for idx,c in digital)
    dynamic=profile=="standard"
    capacity=config.get("hardware_channels",len(routes))
    iq_capacity=config.get("hardware_iq_channels",max(1,len(digital)))
    (directory/"receiver_profile.vh").write_text(
        f"localparam integer CHANNELS={capacity}, IQ_CHANNELS={iq_capacity}, DYNAMIC_ROUTES={int(dynamic)};\n"
        f"localparam [N-1:0] DIGITAL_MASK={n}'h{digital_mask:x};\n"
        f"localparam [CHANNELS-1:0] DIGITAL_IDS={capacity}'h{digital_ids:x};\n")
    model=AudioResampler()
    coeff=np.zeros((8,65),dtype=np.int64)
    for phase in range(8):
        h=model.h[phase::8]
        coeff[phase,:len(h)]=np.rint(h*32768).astype(np.int64)
    (directory/"audio.mem").write_text("".join(f"{int(x)&65535:04x}\n" for x in coeff.flat))
    # Canonical LF bytes regardless of host text-mode newline conversion.
    for name in ("fir.mem","twiddle.mem","audio.mem"):
        path=directory/name
        path.write_bytes(path.read_text(encoding="ascii").encode("ascii"))
    write_fir_groups(directory)
    write_audio_groups(directory)
    digest,profile_id=fingerprint(config,directory)
    with (directory/"receiver_profile.vh").open("a") as stream:
        stream.write(f"localparam [31:0] PMW_PROFILE_ID=32'h{profile_id:08x};\n")
    config.update(profile_sha256=digest,profile_id=profile_id,profile_abi=2 if dynamic else 1)
    (directory/"profile.json").write_text(json.dumps(config,indent=2)+"\n")
    return directory

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory",type=Path)
    p.add_argument("--profile",choices=("compact","standard"),default="standard")
    p.add_argument("--plan",type=Path)
    p.add_argument("--allow-extended-tuning",action="store_true")
    p.add_argument("--standard-capacity",type=int,choices=STANDARD_CAPACITIES,default=STANDARD_CHANNELS)
    a=p.parse_args()
    prepare(a.directory,a.profile,a.plan,a.allow_extended_tuning,standard_capacity=a.standard_capacity)
