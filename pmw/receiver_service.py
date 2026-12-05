"""Base receiver process: one ingest owner, shared archive and independent HTTP listeners.

Input is a portable PMW1 adapter stream, not yet a physical Pluto DMA driver.
PCM blocks must have aligned per-channel sample indexes and squelch state.
"""
import argparse
import json
import threading
import uuid
from pathlib import Path
from http.server import ThreadingHTTPServer
from protocol.framing import read_frame
from .audio_events import AudioEvents
from .live_audio import LiveAudio
from .receiver_log import ReceiverLog
from .receiver_http import handler
from .rf_profiles import configure

class ReceiverService:
    def __init__(self,log,plan,device_id="pluto",profile="standard"):
        self.log=log
        self.device_id=device_id
        self.boot_id=uuid.uuid4().hex
        self.config=configure(plan,profile,allow_candidate=True)
        self.routes=self.config["routes"]
        self.live=LiveAudio(capacity=1024)
        self.audio=AudioEvents(log,device_id,self.boot_id,
            {i:c["frequency_hz"] for i,c in enumerate(self.routes) if "NFM" in c["mode"]},live=self.live)
        self.lock=threading.Lock()
        self.blocks=0
        self.state="waiting_adapter"
        self.last_error=None

    def snapshot(self):
        with self.lock:
            return dict(radio=self.state,boot_id=self.boot_id,profile=self.config["profile"],
                        ingest_blocks=self.blocks,last_error=self.last_error)

    def consume(self,stream):
        with self.lock:
            self.state="adapter_connected"
        try:
            while True:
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
                self.audio.ingest(ch,h["sample_index"],p,h["active"])
                with self.lock:
                    self.blocks+=1
        except Exception as exc:
            with self.lock:
                self.last_error=str(exc)
                self.state="adapter_error"
            raise
        finally:
            self.audio.close()
            with self.lock:
                if self.state!="adapter_error":
                    self.state="adapter_eof"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",required=True)
    p.add_argument("--quota-bytes",type=int,required=True)
    p.add_argument("--input",required=True,help="PMW1 adapter file or named pipe")
    p.add_argument("--device-id",default="pluto")
    p.add_argument("--profile",choices=("standard","compact"),default="standard")
    p.add_argument("--port",type=int,default=8090)
    p.add_argument("--machine-port",type=int,default=8091)
    args=p.parse_args()
    plan=json.loads((Path(__file__).resolve().parents[1]/"config/marine_channels_candidate.json").read_text())
    log=ReceiverLog(args.db,args.quota_bytes)
    service=ReceiverService(log,plan,args.device_id,args.profile)
    def ingest():
        try:
            with open(args.input,"rb") as stream:
                service.consume(stream)
        except Exception as exc:
            with service.lock:
                service.last_error=str(exc)
                service.state="adapter_error"
    with ThreadingHTTPServer(("127.0.0.1",args.port),handler(log,args.device_id,channel_plan=plan,live=service.live,status_provider=service.snapshot)) as ui, ThreadingHTTPServer(("127.0.0.1",args.machine_port),handler(log,args.device_id,machine_only=True,status_provider=service.snapshot)) as machine:
        worker=threading.Thread(target=machine.serve_forever,daemon=True)
        worker.start()
        threading.Thread(target=ingest,daemon=True).start()
        try:
            ui.serve_forever()
        finally:
            machine.shutdown()
            worker.join()

if __name__=="__main__":
    main()
