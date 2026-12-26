"""Offline investigation of FM noise squelch. Not used by receiver or firmware.

IQ24 at 50 kS/s -> approximate current FPGA FM gain and 16 kHz Q15 FIR.
The CORDIC integer approximation is not modeled bit-for-bit. The script
also accepts already demodulated 16-bit mono 16 kHz PCM WAV.
Report energy statistics, never decide or label speech blindly.
"""
import argparse
import json
import wave
import zipfile

import numpy as np
from scipy.signal import butter, firwin, sosfilt, upfirdn


def iq_pcm(raw):
    a = np.frombuffer(raw, np.uint8)
    if a.size % 6 or not a.size:
        raise ValueError("invalid IQ24 length")
    a = a.reshape(-1, 2, 3).astype(np.int32)
    v = a[:, :, 0] | a[:, :, 1] << 8 | a[:, :, 2] << 16
    v = (v ^ 0x800000) - 0x800000
    x = v[:, 0].astype(np.float64) + 1j * v[:, 1]
    # FPGA phase gain 5/128, pi = 2**22; Q15 PCM, first phase invalid.
    phase = np.r_[0., np.angle(x[1:] * np.conj(x[:-1]))]
    pcm = np.clip(np.rint(phase * (2**22 / np.pi) * 5 / 128), -32768, 32767)
    h = np.rint(firwin(513, 5500, fs=400000, window=("kaiser", 8))*8*32768)/32768
    y = upfirdn(h, pcm, up=8, down=25)[:(len(x)*8+24)//25]
    return np.clip(np.rint(y), -32768, 32767).astype(np.int16)


def band_dbfs(pcm, band, skip_seconds=2):
    if pcm.ndim != 1 or len(pcm) < (skip_seconds*16000+160):
        raise ValueError("not enough mono PCM")
    y = sosfilt(butter(2, band, btype="bandpass", fs=16000, output="sos"),
                pcm.astype(np.float64)/32768)
    windows = y[skip_seconds*16000:len(y)//160*160].reshape(-1, 160)
    powers = np.mean(windows*windows, axis=1)
    return 10*np.log10(np.maximum(powers, 1e-14))


def summary(pcm, skip_seconds=2):
    def stats(x):
        return dict(zip(("p10", "median", "p90"), np.round(np.percentile(x,[10,50,90]),2).tolist()))
    return dict(windows=(len(pcm)//160-skip_seconds*100),
                noise_4_5_khz_dbfs=stats(band_dbfs(pcm,(4000,5000),skip_seconds)),
                modulation_300_3000_hz_dbfs=stats(band_dbfs(pcm,(300,3000),skip_seconds)))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+")
    parser.add_argument("--skip-seconds", type=int, default=2)
    a=parser.parse_args()
    if a.skip_seconds < 0:
        parser.error("skip must be nonnegative")
    for path in a.files:
        if path.lower().endswith(".zip"):
            with zipfile.ZipFile(path) as z:
                m=json.loads(z.read("capture.json"))
                if m.get("gap") or m.get("state")!="complete" or m.get("sample_rate_hz")!=50000:
                    raise ValueError("only complete gap-free 50 kHz captures")
                for c in m["channels"]:
                    raw=z.read(c["file"])
                    if len(raw)!=c["samples"]*6:
                        raise ValueError("IQ count mismatch")
                    print(json.dumps(dict(file=path,frequency_hz=c["frequency_hz"],
                        **summary(iq_pcm(raw),a.skip_seconds)),ensure_ascii=False))
        else:
            with wave.open(path,"rb") as f:
                if (f.getnchannels(),f.getsampwidth(),f.getframerate())!=(1,2,16000):
                    raise ValueError("expected mono PCM16 16 kHz WAV")
                pcm=np.frombuffer(f.readframes(f.getnframes()),dtype="<i2")
            print(json.dumps(dict(file=path,**summary(pcm,a.skip_seconds)),ensure_ascii=False))


if __name__=="__main__":
    main()
