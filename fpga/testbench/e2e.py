"""Long ADC-to-PMD1 regression: independent IQ oracle and transport scoreboard.

Finite capture has no final-page drain in PMD1 v1. Validate every complete
page and every complete record within it; report rather than hide the suffix.
"""
import argparse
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
from pmw.dma_adapter import DMAAdapter
from pmw.plan_builder import build,expand,factory_request,STANDARD_CAPACITIES,STANDARD_CHANNELS
from pmw.route_control import payload as route_payload
from pmw.dma_compact import compact_records,HEADER,MAGIC
from fpga.synthesis.prepare_channelizer import prepare

FRAMES=544
# At 544 frames the last voice watermark may still be in the partial PMD1 page.
# Leave enough traffic after frame 499 to observe it on every 30-slot plan.
STANDARD_FRAMES=800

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
    verify_capture(work,model,a,b,routes,"")

def verify_capture(work,model,a,b,routes,suffix,config=None,*,frames=FRAMES):
    monitor=[tuple(map(int,l.split())) for l in (work/f"e2e_monitor{suffix}.txt").read_text().splitlines()]
    # Exact digital IQ against independent integer PFB; PCM/metrics against
    # pre-transport RTL taps (not an independent audio arithmetic oracle).
    expected_iq=[(2,ch,k*model.hop,int(a[k,bidx]),int(b[k,bidx]),0)
                 for k in range(frames) for ch,(bidx,mode) in enumerate(routes) if mode in ("AIS","DSC","AIS_AMRD","ASM","IQ")]
    assert [r for r in monitor if r[0]==2]==expected_iq
    groups={}
    for rec in monitor:
        groups.setdefault(rec[:2],[]).append(rec)
    for ch,(bidx,mode) in enumerate(routes):
        if mode in ("AIS","DSC","AIS_AMRD","ASM","IQ"):
            assert len(groups[2,ch])==frames
        else:
            pcm=groups[1,ch]
            assert len(pcm)==(frames*8+24)//25
            assert [r[2] for r in pcm]==[((k*25)//8)*model.hop for k in range(len(pcm))]
        metrics=groups[3,ch]
        assert len(metrics)==1 and metrics[0][2]==499*model.hop
        power=sum(int(a[k,bidx])**2+int(b[k,bidx])**2 for k in range(500))
        assert metrics[0][3:]==(power,4096*500,16), ("metric",ch,metrics[0],power)
    raw=(work/f"e2e_pages{suffix}.bin").read_bytes()
    actual,full,payload,pos=decode_complete(raw,model.hop)
    offsets={}
    for rec in actual:
        key=rec[:2];idx=offsets.get(key,0)
        assert idx<len(groups[key]) and rec==groups[key][idx], ("DMA mismatch",rec,idx)
        offsets[key]=idx+1
    assert {ch for kind,ch in offsets if kind==1}=={ch for kind,ch in groups if kind==1}
    assert {ch for kind,ch in offsets if kind==2}=={ch for kind,ch in groups if kind==2}
    if config is not None:
        iq=[]; metrics=[]; pcm=[]
        adapter=DMAAdapter(config,lambda *r:pcm.append(r),lambda *r:iq.append(r),lambda *r:metrics.append(r))
        for rec in actual:
            adapter.accept(rec)
        assert iq==[(ch,frame,x,y) for kind,ch,frame,x,y,flags in actual if kind==2]
        assert metrics==[(ch,frame,x,y,flags) for kind,ch,frame,x,y,flags in actual if kind==3]
        assert {rec[0] for rec in metrics}==set(range(len(routes))), "incomplete metric watermark coverage"
        # Explicitly flush *confirmed* PCM only. PMD1 has no finite tail drain.
        for ch,state in adapter.states.items():
            adapter.flush(ch,state)
        pcm_samples={}
        for ch,index,chunk,_ in pcm:
            values=pcm_samples.setdefault(ch,[])
            assert index==len(values)
            values.extend(np.frombuffer(chunk,dtype="<i2").tolist())
        assert set(pcm_samples)==set(adapter.states)
        for ch,values in pcm_samples.items():
            assert values==[r[3] for r in groups[1,ch]][:len(values)]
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
    print(f"PASS E2E Python N={len(a[0])}{suffix}: {len(actual)} records, {full//8192} pages, "
          f"{len(payload)-pos} split-record bytes, {len(raw)-full} partial-page bytes, "
          f"{expected_complete-pos} complete-record bytes outside validated prefix",flush=True)

def decode_complete(raw,hop):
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
    actual=list(compact_records(io.BytesIO(payload[:pos]),hop))
    return actual,full,payload,pos

def standard_cases(capacity=STANDARD_CHANNELS):
    first=factory_request("standard",standard_capacity=capacity)
    lo=first["lo_hz"]
    # Move the map and change the meaning/type of dense IDs; include all-IQ
    # as a nominal transport stress case, independent of factory priorities.
    second={"lo_hz":lo,"channels":[
        {"channel":f"test-{i}","frequency_hz":lo+(i*3+1)*25000,"mode":"IQ"}
        for i in range(capacity)]}
    third=dict(second,channels=[dict(c,mode="NFM") for c in second["channels"]])
    configs=[build(req,"standard",allow_extended_tuning=True,standard_capacity=capacity) for req in (first,second,third)]
    assert configs[2]["voice_channels"]==capacity
    assert configs[0]["plan_id"]!=configs[1]["plan_id"]
    assert configs[0]["digital_channels"] in range(1,capacity) and configs[1]["digital_channels"]==capacity
    assert len({r["fft_bin"] for r in configs[1]["routes"]})==capacity
    too_many=dict(second,channels=second["channels"]+[
        {"channel":"over-capacity","frequency_hz":lo+110*25000,"mode":"IQ"}])
    assert len(expand(too_many))==capacity+1
    try:
        build(too_many,"standard",allow_extended_tuning=True,standard_capacity=capacity)
    except ValueError as exc:
        assert str(capacity) in str(exc)
    else:
        raise AssertionError("over-capacity Standard frequencies compiled")
    return configs

def prepare_standard(work, frames=STANDARD_FRAMES, capacity=STANDARD_CHANNELS):
    work=work.resolve()
    work.mkdir(parents=True,exist_ok=True)
    inputs=prepare(work/"standard_epoch_inputs","standard",standard_capacity=capacity)
    for name in ("fir.mem","twiddle.mem"):
        (work/f"standard_epoch_{name}").write_bytes((inputs/name).read_bytes())
    for name in ("fir.mem","fir_groups.mem","audio.mem","audio_groups.mem"):
        (work/name).write_bytes((inputs/name).read_bytes())
    cases=[]
    for epoch,config in enumerate(standard_cases(capacity)):
        model=FixedPFB(512,compact=False)
        rng=np.random.default_rng(77+epoch)
        i,q=rng.integers(-1000,1000,(2,model.taps+(frames-1)*model.hop),dtype=np.int64)
        _,a,b=model.push_integer((i+1j*q)/model.adc_scale)
        np.savetxt(work/f"e2e_iq_{epoch}.txt",np.column_stack((i,q)),fmt="%d")
        (work/f"e2e_routes_{epoch}.txt").write_bytes(route_payload(config))
        cases.append((model,a,b,[(r["fft_bin"],r["mode"]) for r in config["routes"]],config))
    (work/"standard_epoch_params.vh").write_text(
        f"localparam integer PHASE_SHIFT={cases[0][0].phase_shift};\n")
    return cases

def verify_short_capture(work, epoch, model, a, b, configs, frames):
    monitor=[tuple(map(int,line.split())) for line in (work/f"e2e_monitor_{epoch}.txt").read_text().splitlines()]
    routes=configs["routes"]
    iq=[(2,ch,k*model.hop,int(a[k,r["fft_bin"]]),int(b[k,r["fft_bin"]]),0)
        for k in range(frames) for ch,r in enumerate(routes) if r["kind"]=="digital"]
    assert [row for row in monitor if row[0]==2]==iq, "short capture IQ mismatch"
    for ch,r in enumerate(routes):
        if r["kind"]=="voice":
            assert [row[2] for row in monitor if row[:2]==(1,ch)]==[
                ((k*25)//8)*model.hop for k in range((frames*8+24)//25)], "short PCM cadence mismatch"
    print(f"PASS short Standard epoch {epoch}: {len(iq)} exact IQ samples; PCM cadence verified")

def run_standard(work, *, smoke=False, core_mhz=100, capacity=STANDARD_CHANNELS):
    work=work.resolve()
    frames=12 if smoke else STANDARD_FRAMES
    cases=prepare_standard(work,frames,capacity)
    out=work/"e2e_standard_epochs.vvp"
    overrides=[f"-Ptb_standard_epochs.CAPACITY={capacity}",f"-Ptb_standard_epochs.FRAMES={frames}"]+(["-Ptb_standard_epochs.REQUIRE_PAGES=0",
                f"-Ptb_standard_epochs.CORE_PERIOD_NS={1000/core_mhz:.6f}"] if smoke else [])
    subprocess.run(["iverilog","-g2012","-I",str(work),"-s","tb_standard_epochs",*overrides,"-o",str(out),
                    *[str(p) for p in sorted((ROOT/"fpga/rtl").glob("*.sv"))],
                    str(ROOT/"fpga/testbench/tb_standard_epochs.sv")],check=True,cwd=work)
    subprocess.run(["vvp",str(out)],check=True,cwd=work,timeout=120 if smoke else 1800)
    for epoch,(model,a,b,routes,config) in enumerate(cases):
        if smoke: verify_short_capture(work,epoch,model,a,b,config,frames)
        else: verify_capture(work,model,a,b,routes,f"_{epoch}",config,frames=frames)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description="Run only the dynamic Standard E2E regression")
    parser.add_argument("--work-dir",type=Path,required=True)
    parser.add_argument("--prepare-only",action="store_true",
                        help="generate Standard fixtures without invoking HDL tools")
    parser.add_argument("--smoke",action="store_true",
                        help="three 12-frame epochs; checks IQ and PCM cadence, not complete DMA pages")
    parser.add_argument("--core-mhz",type=int,choices=(95,100),default=100,
                        help="core timing in the short functional test; not a hardware timing result")
    parser.add_argument("--standard-capacity",type=int,choices=STANDARD_CAPACITIES,default=STANDARD_CHANNELS)
    args=parser.parse_args()
    if args.core_mhz!=100 and (not args.smoke or args.prepare_only):
        parser.error("--core-mhz 95 requires --smoke")
    if args.prepare_only:
        prepare_standard(args.work_dir,12 if args.smoke else STANDARD_FRAMES,args.standard_capacity)
    else:
        run_standard(args.work_dir,smoke=args.smoke,core_mhz=args.core_mhz,capacity=args.standard_capacity)
