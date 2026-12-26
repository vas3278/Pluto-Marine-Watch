"""Generate/measure 30-route PMD1 replay; not a physical Pluto speed test."""
import argparse,hashlib,json,math,random,struct,tempfile,time,zipfile
from pathlib import Path
from pmw.dma_compact import HEADER,MAGIC
from pmw.dma_pages import PAGE_MAGIC,PAGE_BYTES
from pmw.plan_builder import build,factory_request
from pmw.receiver_log import ReceiverLog
from pmw.receiver_service import ReceiverService
from protocol.framing import decode

def inputs():
    req=factory_request(standard_capacity=30)
    return req,build(req,allow_extended_tuning=True,standard_capacity=30)

def make(path,seconds,iq_zip,open_routes):
    _,cfg=inputs();voice=[i for i,r in enumerate(cfg["routes"]) if r["kind"]=="voice"]
    digit=[i for i,r in enumerate(cfg["routes"]) if r["kind"]=="digital"];hop=cfg["hop"]
    with zipfile.ZipFile(iq_zip) as z:
        m=json.loads(z.read("capture.json"))
        if m["gap"] or m["sample_rate_hz"]!=50000:raise ValueError("invalid input capture")
        iq={c["frequency_hz"]:z.read(c["file"]) for c in m["channels"]}
    # 16 kHz synthetic voice-like amplitude envelope and highband noise case.
    rnd=random.Random(274)
    def pcm(opened):
        values=[]
        for n in range(seconds*16000):
            v=6000*(.65+.35*math.sin(2*math.pi*5*n/16000))*math.sin(2*math.pi*1000*n/16000)+rnd.gauss(0,200) if opened else 11000*math.sin(2*math.pi*4500*n/16000)+rnd.gauss(0,3000)
            values.append(max(-32768,min(32767,round(v))))
        return struct.pack("<%dh"%len(values),*values)
    good,bad=pcm(True),pcm(False)
    raw=bytearray();seq=0;ord_iq=0
    def add(kind,ch,count,start,data,flags=0):
        raw.extend(HEADER.pack(MAGIC,kind,ch,count,flags,start));raw.extend(data)
    with path.open("wb") as f:
        for tick in range(seconds*100):
            for i,ch in enumerate(voice):
                data=good if i<open_routes else bad
                for off in range(tick*160,(tick+1)*160,32):
                    add(1,ch,32,off,data[off*2:(off+32)*2])
            while ord_iq+32<=(tick+1)*500:
                for ch in digit:
                    data=iq.get(cfg["routes"][ch]["frequency_hz"])
                    start=ord_iq*6
                    payload=data[start:start+192] if data is not None else bytes(192)
                    if len(payload)!=192:raise ValueError("short IQ fixture")
                    add(2,ch,32,ord_iq,payload)
                ord_iq+=32
            for ch in range(len(cfg["routes"])):
                add(3,ch,1,(499+500*tick)*hop,struct.pack("<QQ",1000000,1000),17)
            while len(raw)>=PAGE_BYTES-24:
                p=bytes(raw[:PAGE_BYTES-24]);del raw[:PAGE_BYTES-24]
                f.write(struct.pack("<QQ",PAGE_MAGIC,seq)+p+bytes(8));seq+=1
    print(json.dumps(dict(pages=seq,bytes=path.stat().st_size,seconds=seconds,open_routes=open_routes,partial_bytes=len(raw))))

def run(path,library,parser,mode,seconds):
    req,cfg=inputs()
    legacy={"plan_id":cfg["plan_id"],"quiet_power_sum":{str(r["frequency_hz"]):1000 for r in cfg["routes"] if r["kind"]=="voice"}} if mode=="legacy" else None
    with tempfile.TemporaryDirectory() as d:
        log=ReceiverLog(Path(d)/"ring",16000000);svc=ReceiverService(log,req,standard_capacity=30,
              native_dma_path=parser,fm_squelch=mode in ("0","3"),fm_sql_library=library,ais_decode=True,bench_calibration=legacy)
        if mode in ("0","3"):svc.squelch_settings({"global":int(mode)})
        svc.prepare_ingest("dma_pages",dma_reader="sync",is_dma_device=True)
        t=time.perf_counter();cpu=time.process_time();err=None
        try:
            with path.open("rb") as f:svc.consume(f,"dma_pages")
        except ValueError as e:
            err=str(e)
            if err not in ("truncated compact DMA","unconfirmed PCM tail"):raise
        elapsed=time.perf_counter()-t;cput=time.process_time()-cpu
        s=svc.snapshot();hashes={};rows=0;pcm=0
        with log.connect_read() as db:
            for rec, in db.execute("SELECT record FROM receiver_log ORDER BY cursor"):
                h,data=decode(rec)
                if h["type"]=="AUDIO":
                    hashes.setdefault(h["channel"],hashlib.sha256()).update(data);pcm+=len(data)//2;rows+=1
        print(json.dumps(dict(mode=mode,elapsed=round(elapsed,3),cpu=round(cput,3),signal_seconds=seconds,
           replay_factor=round(seconds/elapsed,2),blocks=s["ingest_blocks"],iq_samples=s["digital_iq_samples"],
           archive_rows=rows,archive_pcm_samples=pcm,channels=len(hashes),pcm_hashes={k:v.hexdigest() for k,v in hashes.items()},
           ais=s.get("ais_stats"),ais_error=s.get("ais_error"),radio=s["radio"],tail=err,
           sql=svc.bench_gate.health_summary() if svc.bench_gate else None)))

def main():
    a=argparse.ArgumentParser(description=__doc__);sub=a.add_subparsers(dest="action",required=True)
    b=sub.add_parser("make");b.add_argument("path",type=Path);b.add_argument("iq_zip",type=Path);b.add_argument("--seconds",type=int,default=8);b.add_argument("--open-routes",type=int,default=24)
    b=sub.add_parser("run");b.add_argument("path",type=Path);b.add_argument("library",type=Path);b.add_argument("parser",type=Path);b.add_argument("mode",choices=("raw","legacy","0","3"));b.add_argument("--seconds",type=int,default=8)
    x=a.parse_args()
    if x.action=="make":make(x.path,x.seconds,x.iq_zip,x.open_routes)
    else:run(x.path,x.library,x.parser,x.mode,x.seconds)
if __name__=="__main__":main()
