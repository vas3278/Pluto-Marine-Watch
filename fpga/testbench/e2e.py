"""Long ADC-to-PMD1 regression: independent IQ oracle and transport scoreboard.

Finite capture has no final-page drain in PMD1 v1. Validate every complete
page and every complete record within it; report rather than hide the suffix.
"""
import io
import json
from pathlib import Path
import subprocess
import sys
import numpy as np
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/"fpga/reference")]
from fixed_pfb import FixedPFB
from pmw.dma_pages import DMAPageReader
from pmw.dma_compact import compact_records,HEADER,MAGIC

FRAMES=544

def run(work,n):
    model=FixedPFB(n,compact=(n==256))
    rng=np.random.default_rng(77)
    i,q=rng.integers(-1000,1000,(2,model.taps+(FRAMES-1)*model.hop),dtype=np.int64)
    _,a,b=model.push_integer((i+1j*q)/model.adc_scale)
    np.savetxt(work/"e2e_iq.txt",np.column_stack((i,q)),fmt="%d")
    plan=json.loads((ROOT/"config/marine_channels_candidate.json").read_text())
    routes=sorted((((c["frequency_hz"]-plan["lo_hz"])//25000)%n,c["mode"]) for c in plan["channels"])
    assert len(routes)==93 and sum(m in ("AIS","DSC","AIS_AMRD","ASM","IQ") for _,m in routes)==6
    out=work/"e2e.vvp"
    subprocess.run(["iverilog","-g2012","-I",str(work),"-s","tb_receiver_e2e","-P",f"tb_receiver_e2e.N={n}",
                    "-o",str(out),*[str(p) for p in sorted((ROOT/"fpga/rtl").glob("*.sv"))],
                    str(ROOT/"fpga/testbench/tb_receiver_e2e.sv")],check=True,cwd=work)
    subprocess.run(["vvp",str(out)],check=True,cwd=work,timeout=900)
    monitor=[tuple(map(int,l.split())) for l in (work/"e2e_monitor.txt").read_text().splitlines()]
    # Exact digital IQ against independent integer PFB; PCM/metrics against
    # pre-transport RTL taps (not an independent audio arithmetic oracle).
    expected_iq=[(2,ch,k*model.hop,int(a[k,bidx]),int(b[k,bidx]),0)
                 for k in range(FRAMES) for ch,(bidx,mode) in enumerate(routes) if mode in ("AIS","DSC","AIS_AMRD","ASM","IQ")]
    assert [r for r in monitor if r[0]==2]==expected_iq
    groups={}
    for rec in monitor:
        groups.setdefault(rec[:2],[]).append(rec)
    for ch,(bidx,mode) in enumerate(routes):
        if mode in ("AIS","DSC","AIS_AMRD","ASM","IQ"):
            assert len(groups[2,ch])==FRAMES
        else:
            pcm=groups[1,ch]
            assert len(pcm)==(FRAMES*8+24)//25
            assert [r[2] for r in pcm]==[((k*25)//8)*model.hop for k in range(len(pcm))]
        metrics=groups[3,ch]
        assert len(metrics)==1 and metrics[0][2]==499*model.hop
        power=sum(int(a[k,bidx])**2+int(b[k,bidx])**2 for k in range(500))
        assert metrics[0][3:]==(power,4096*500,16), ("metric",ch,metrics[0],power)
    raw=(work/"e2e_pages.bin").read_bytes()
    full=len(raw)//8192*8192
    reader=DMAPageReader(io.BytesIO(raw[:full]))
    payload=bytearray()
    while chunk:=reader.read(8192):
        payload.extend(chunk)
    # A complete page may end midway through a PMW2 record.
    pos=0
    while len(payload)-pos>=16:
        magic,kind,ch,count,flags,start=HEADER.unpack_from(payload,pos)
        assert magic==MAGIC and kind in (1,2,3)
        size={1:80,2:208,3:32}[kind]
        if len(payload)-pos<size:
            break
        pos+=size
    actual=list(compact_records(io.BytesIO(payload[:pos]),model.hop))
    offsets={}
    for rec in actual:
        key=rec[:2];idx=offsets.get(key,0)
        assert idx<len(groups[key]) and rec==groups[key][idx], ("DMA mismatch",rec,idx)
        offsets[key]=idx+1
    assert len({ch for kind,ch in offsets if kind==1})==87
    assert len({ch for kind,ch in offsets if kind==2})==6
    # Bound missing suffix: incomplete per-channel blocks plus one partial
    # page and at most one record split by the page boundary.
    for key,seq in groups.items():
        missing=len(seq)-offsets.get(key,0)
        assert missing>=0
    # Completed records occupy exactly the accounted payload bytes; compare
    # entire per-route prefixes, including every metric that reaches DMA.
    expected_complete=sum((len(seq)//32)*(80 if key[0]==1 else 208) if key[0]!=3 else len(seq)*32
                          for key,seq in groups.items())
    assert 0<=expected_complete-pos<8192+208, (expected_complete,pos)
    print(f"PASS E2E Python N={n}: {len(actual)} records, {full//8192} pages, "
          f"{len(payload)-pos} split-record bytes, {len(raw)-full} partial-page bytes, "
          f"{expected_complete-pos} complete-record bytes outside validated prefix",flush=True)
