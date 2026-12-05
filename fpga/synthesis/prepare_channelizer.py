"""Prepare reproducible standalone channelizer synthesis inputs."""
import argparse
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"fpga/reference"))
sys.path.insert(0,str(ROOT))
from export_fir import export
from export_twiddles import export_twiddles
from pmw.rf_profiles import configure
from resampler import AudioResampler
import numpy as np

def prepare(directory, profile):
    directory=Path(directory).resolve()
    directory.mkdir(parents=True,exist_ok=True)
    plan=json.loads((ROOT/"config/marine_channels_candidate.json").read_text())
    config=configure(plan,profile,allow_candidate=True)
    n=config["fft_size"]
    metadata=export(directory,n)
    export_twiddles(directory/"twiddle.mem",n)
    mask=int.from_bytes(bytes.fromhex(config["mask_hex"]),"little")
    (directory/"profile.vh").write_text(
        f"localparam integer N={n}, SHIFT={metadata['phase_shift']};\n"
        f"localparam [N-1:0] MASK={n}'h{mask:x};\n")
    routes=config["routes"]
    digital=[(idx,c) for idx,c in enumerate(routes) if c["mode"] in ("AIS","DSC")]
    digital_mask=sum(1<<c["fft_bin"] for idx,c in digital)
    digital_ids=sum(1<<idx for idx,c in digital)
    (directory/"receiver_profile.vh").write_text(
        f"localparam integer CHANNELS={len(routes)}, IQ_CHANNELS={len(digital)};\n"
        f"localparam [N-1:0] DIGITAL_MASK={n}'h{digital_mask:x};\n"
        f"localparam [CHANNELS-1:0] DIGITAL_IDS={len(routes)}'h{digital_ids:x};\n")
    model=AudioResampler()
    coeff=np.zeros((8,65),dtype=np.int64)
    for phase in range(8):
        h=model.h[phase::8]
        coeff[phase,:len(h)]=np.rint(h*32768).astype(np.int64)
    (directory/"audio.mem").write_text("".join(f"{int(x)&65535:04x}\n" for x in coeff.flat))
    (directory/"profile.json").write_text(json.dumps(config,indent=2)+"\n")
    return directory

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory",type=Path)
    p.add_argument("--profile",choices=("compact","standard"),default="standard")
    a=p.parse_args()
    prepare(a.directory,a.profile)
