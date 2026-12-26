"""Private offline replay of gate on previously recorded IQ; no data uploaded."""
import argparse,json,zipfile
from pathlib import Path
from pmw.fm_squelch import open_library,Stream
from tools.pmw_sql_replay import iq_pcm

def replay(lib,pcm,level):
    st=Stream(lib);on=total=0
    def emit(at,payload,active):
        nonlocal on,total
        if at>=32000:
            n=len(payload)//2;total+=n;on+=n if active else 0
    for i in range(0,len(pcm),160):
        st.feed(i,pcm[i:i+160].astype("<i2").tobytes(),True,level,emit)
    return dict(level=level,open_percent=round(100*on/max(1,total),3),windows=st.snapshot[-1])

def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("library",type=Path);a.add_argument("captures",nargs="+",type=Path);args=a.parse_args()
    lib=open_library(args.library)
    for path in args.captures:
        with zipfile.ZipFile(path) as z:
            m=json.loads(z.read("capture.json"))
            if m.get("gap") or m.get("state")!="complete" or m.get("sample_rate_hz")!=50000:raise ValueError("invalid capture")
            for c in m["channels"]:
                raw=z.read(c["file"])
                if len(raw)!=c["samples"]*6:raise ValueError("IQ count mismatch")
                pcm=iq_pcm(raw)
                print(json.dumps(dict(file=path.name,frequency_hz=c["frequency_hz"],levels=[replay(lib,pcm,l) for l in range(10)])))
if __name__=="__main__":main()
