"""Export exact integer FIR coefficients and scaling metadata for RTL."""
import argparse
import json
from pathlib import Path
from fixed_pfb import FixedPFB

def export(directory, bins):
    model = FixedPFB(bins, compact=(bins == 256))
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "fir.mem").write_text("".join(f"{int(v)&65535:04x}\n" for v in model.h))
    metadata = dict(bins=bins, taps=len(model.h), hop=model.hop,
                    sample_rate_hz=model.fs, coefficient_bits=16,
                    phase_shift=model.phase_shift, gain=model.gain,
                    adc_bits=model.adc_bits, output_scale=model.scale)
    (directory / "fir.json").write_text(json.dumps(metadata, indent=2)+"\n")
    return metadata

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory",type=Path)
    p.add_argument("--bins",type=int,choices=(256,512),default=512)
    a=p.parse_args()
    export(a.directory,a.bins)
