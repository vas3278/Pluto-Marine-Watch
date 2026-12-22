"""Base receiver process: one ingest owner, shared archive and independent HTTP listeners.

Input is a portable PMW1 adapter stream, not yet a physical Pluto DMA driver.
PCM blocks must have aligned per-channel sample indexes and squelch state.
"""
import argparse
import json
import os
import stat
import threading
import signal
import uuid
from pathlib import Path
from http.server import ThreadingHTTPServer
from protocol.framing import read_frame
from .audio_events import AudioEvents
from .live_audio import LiveAudio
from .receiver_log import ReceiverLog
from .receiver_http import handler
from .plan_builder import STANDARD_CAPACITIES, STANDARD_CHANNELS, build, factory_request
from .rx_only import verify_rx_only
from .route_control import stage, verify_device_capacity
from .dma_adapter import DMAAdapter, records
from .dma_compact import compact_records
from .dma_pages import DMAPageReader

class ReceiverService:
    def __init__(self,log,plan,device_id="pluto",profile="standard",allow_extended_tuning=True,
                 *,standard_capacity=STANDARD_CHANNELS):
        self.log=log
        self.device_id=device_id
        self.boot_id=uuid.uuid4().hex
        self.config=build(plan,profile,allow_extended_tuning=allow_extended_tuning,standard_capacity=standard_capacity)
        self.routes=self.config["routes"]
        self.live=LiveAudio(capacity=1024)
        self.audio=AudioEvents(log,device_id,self.boot_id,
            {i:c["frequency_hz"] for i,c in enumerate(self.routes) if c["kind"]=="voice"},live=self.live,
            channel_labels={i:c["channel"] for i,c in enumerate(self.routes) if c["kind"]=="voice"},
            plan_id=self.config["plan_id"])
        self.lock=threading.Lock()
        self.blocks=0
        self.iq_samples=0
        self.metrics={}
        self.state="waiting_adapter"
        self.last_error=None
        self.stop_requested=threading.Event()

    def snapshot(self):
        with self.lock:
            return dict(radio=self.state,boot_id=self.boot_id,profile=self.config["profile"],plan_id=self.config["plan_id"],
                        hardware_channels=self.config.get("hardware_channels"),ingest_blocks=self.blocks,last_error=self.last_error,
                        digital_iq_samples=self.iq_samples, digital_decoder="not_connected")

    def ingest_pcm(self,ch,index,pcm,active):
        self.audio.ingest(ch,index,pcm,active)
        with self.lock:
            self.blocks+=1

    def ingest_iq(self,ch,frame,i,q):
        # Count only until local digital decoder is connected.
        with self.lock:
            self.iq_samples+=1

    def ingest_metric(self,ch,frame,power,noise,flags):
        with self.lock:
            self.metrics[self.routes[ch]["frequency_hz"]]=dict(frame=frame,power_sum=power,noise_sum=noise,rx_active=bool(flags&1))

    def metric_snapshot(self):
        with self.lock:
            return dict(self.metrics)

    def consume(self,stream,input_format="pmw1"):
        with self.lock:
            self.state="adapter_connected"
        failed=False
        try:
            if input_format in ("dma32","dma_compact","dma_pages"):
                adapter=DMAAdapter(self.config,self.ingest_pcm,self.ingest_iq,self.ingest_metric)
                if input_format=="dma_pages":
                    stream=DMAPageReader(stream)
                source=records(stream) if input_format=="dma32" else compact_records(stream,self.config["hop"])
                for record in source:
                    if self.stop_requested.is_set():
                        failed=True
                        return
                    adapter.accept(record)
                adapter.finish()
                return
            if input_format!="pmw1":
                raise ValueError("unsupported input format")
            while not self.stop_requested.is_set():
                rec=read_frame(stream)
                if rec is None:
                    break
                h,p=rec
                if h.get("type")!="PCM_BLOCK":
                    raise ValueError("unsupported adapter record")
                ch=h.get("channel_id")
                if type(ch) is not int or ch not in self.audio.states:
                    raise ValueError("invalid voice route")
                if h.get("sample_rate_hz")!=16000 or len(p)>32000:
                    raise ValueError("invalid PCM format")
                self.ingest_pcm(ch,h["sample_index"],p,h["active"])
        except Exception as exc:
            failed=True
            with self.lock:
                self.last_error=str(exc)
                self.state="adapter_error"
                self.metrics.clear()
            raise
        finally:
            try:
                self.audio.close(fault=failed or self.stop_requested.is_set())
            except Exception as exc:
                with self.lock:
                    self.last_error=str(exc)
                    self.state="adapter_error"
                raise
            with self.lock:
                if self.state!="adapter_error":
                    self.state="stopped" if self.stop_requested.is_set() else "adapter_eof"
                for metric in self.metrics.values():
                    metric["rx_active"]=False
                    metric["stale"]=True

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",required=True)
    p.add_argument("--quota-bytes",type=int,required=True)
    p.add_argument("--physical-limit",type=int)
    p.add_argument("--reserve-bytes",type=int,default=0)
    p.add_argument("--input",required=True,help="Adapter file or named pipe")
    p.add_argument("--input-format",choices=("pmw1","dma32","dma_compact","dma_pages"),default="pmw1")
    p.add_argument("--device-id",default="pluto")
    p.add_argument("--profile",choices=("standard","compact"),default="standard")
    p.add_argument("--standard-capacity",type=int,choices=STANDARD_CAPACITIES,default=STANDARD_CHANNELS)
    p.add_argument("--port",type=int,default=8090)
    p.add_argument("--ui-bind",default="127.0.0.1",help="Explicit trusted USB/LAN interface address; no authentication yet")
    p.add_argument("--machine-port",type=int,default=8091)
    p.add_argument("--plan",type=Path,help="Explicit plan request; restart required")
    p.add_argument("--allow-extended-tuning",action="store_true")
    p.add_argument("--rx-only-board",action="store_true",help="Require RX-only board DT and verified AD9361 sampling rate/LO")
    p.add_argument("--bench-route-control",type=Path,help="Explicit routes sysfs file for the epoch-controlled DMA bench driver")
    p.add_argument("--confirm-bench-rf-configured",action="store_true",
                   help="Confirm external RF setup matches the plan LO; this service does not retune")
    args=p.parse_args()
    if args.profile!="standard" and args.standard_capacity!=STANDARD_CHANNELS:
        p.error("--standard-capacity 30 requires Standard")
    if args.bench_route_control and (args.profile!="standard" or args.input_format!="dma_pages"
                                    or not args.confirm_bench_rf_configured):
        p.error("bench route programming requires Standard, dma_pages and explicit RF setup confirmation")
    if args.rx_only_board and not args.bench_route_control:
        p.error("--rx-only-board requires explicit bench route programming")
    if args.confirm_bench_rf_configured and not args.bench_route_control:
        p.error("RF setup confirmation is only used with --bench-route-control")
    plan=json.loads(args.plan.read_text(encoding="utf-8")) if args.plan else factory_request(args.profile,standard_capacity=args.standard_capacity)
    log=ReceiverLog(args.db,args.quota_bytes,args.physical_limit,args.reserve_bytes)
    service=ReceiverService(log,plan,args.device_id,args.profile,allow_extended_tuning=args.plan is None or args.allow_extended_tuning,
                            standard_capacity=args.standard_capacity)
    def ingest():
        try:
            if args.input_format=="dma_pages" and args.profile=="standard":
                device=os.stat(args.input)
                if stat.S_ISCHR(device.st_mode) and not args.bench_route_control:
                    raise ValueError("direct Standard DMA needs explicit bench route staging")
                if args.bench_route_control:
                    if not stat.S_ISCHR(device.st_mode):
                        raise ValueError("bench route staging requires a DMA character device")
                    control=Path(f"/sys/dev/char/{os.major(device.st_rdev)}:{os.minor(device.st_rdev)}/routes")
                    if not args.bench_route_control.samefile(control):
                        raise ValueError("route control does not belong to the selected DMA device")
                    verify_rx_only(service.config,required=args.rx_only_board)
                    verify_device_capacity(control,service.config["hardware_channels"])
                    stage(control,service.config)
            with open(args.input,"rb") as stream:
                service.consume(stream,args.input_format)
        except Exception as exc:
            with service.lock:
                service.last_error=str(exc)
                service.state="adapter_error"
    with ThreadingHTTPServer((args.ui_bind,args.port),handler(log,args.device_id,receiver_config=service.config,live=service.live,status_provider=service.snapshot,metric_provider=service.metric_snapshot)) as ui, ThreadingHTTPServer(("127.0.0.1",args.machine_port),handler(log,args.device_id,machine_only=True,status_provider=service.snapshot)) as machine:
        worker=threading.Thread(target=machine.serve_forever,daemon=True)
        worker.start()
        ingestion=threading.Thread(target=ingest,daemon=True)
        ingestion.start()
        def stop_signal(signum,frame):
            raise KeyboardInterrupt
        signal.signal(signal.SIGTERM,stop_signal)
        try:
            ui.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            service.stop_requested.set()
            ingestion.join(timeout=3)
            if ingestion.is_alive():
                print('PMW: adapter blocked; incomplete recording remains unplayable',flush=True)
            machine.shutdown()
            worker.join()

if __name__=="__main__":
    main()
