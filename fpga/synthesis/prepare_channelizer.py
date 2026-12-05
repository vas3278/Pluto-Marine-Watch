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
    (directory/"profile.json").write_text(json.dumps(config,indent=2)+"\n")
    return directory

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory",type=Path)
    p.add_argument("--profile",choices=("compact","standard"),default="standard")
    a=p.parse_args()
    prepare(a.directory,a.profile)
