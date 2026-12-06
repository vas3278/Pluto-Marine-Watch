"""Machine feed client using the Python standard library on Windows/Linux."""
import argparse
import json
import time
from urllib.request import urlopen
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from .desktop_inbox import Inbox
from protocol.framing import read_frame

class MachineClient:
    def __init__(self,base,inbox,expected_device,timeout=10):
        self.base=base.rstrip("/")
        self.inbox=inbox
        self.source=expected_device
        self.timeout=timeout
    def health(self):
        with urlopen(self.base+"/api/v1/health",timeout=self.timeout) as r:
            h=json.load(r)
        if h["device_id"]!=self.source or not h.get("archive_id"):
            raise ValueError("receiver identity mismatch")
        return h
    def receive(self,stream=True):
        health=self.health()
        archive=health["archive_id"]
        cursor=self.inbox.cursor(self.source,archive)
        if cursor>health["archive"]["latest"]:
            raise ValueError("receiver cursor rolled back")
        endpoint="stream" if stream else "log"
        query=urlencode(dict(after=cursor,archive_id=archive,limit=256))
        try:
            response=urlopen(self.base+"/api/v1/"+endpoint+"?"+query,timeout=self.timeout)
        except HTTPError as exc:
            with exc:
                if exc.code==410:
                    body=json.load(exc)
                    floor=body["resume_after"]
                    if type(floor) is not int or floor<=cursor:
                        raise ValueError("invalid loss response")
                    self.inbox.mark_loss(self.source,archive,floor)
                    return 0
                if exc.code==409:
                    return 0
                raise
        count=0
        with response:
            if response.headers.get("X-PMW-Archive-ID")!=archive:
                raise ValueError("archive identity changed")
            pending=[]
            size=0
            while True:
                try:
                    record=read_frame(response)
                except (OSError,ValueError):
                    if pending:
                        self.inbox.commit(self.source,archive,pending)
                    raise
                if record is None:
                    break
                header,payload=record
                if header.get("device_id")!=self.source:
                    raise ValueError("record device mismatch")
                pending.append(record)
                size+=len(payload)
                count+=1
                if len(pending)>=64 or size>=512*1024 or header.get("type") in ("EVENT_START","AUDIO","EVENT_END","GAP","DATA"):
                    self.inbox.commit(self.source,archive,pending)
                    pending=[]
                    size=0
            if pending:
                self.inbox.commit(self.source,archive,pending)
        return count

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--url",required=True)
    p.add_argument("--device-id",required=True)
    p.add_argument("--db",required=True)
    p.add_argument("--once",action="store_true")
    args=p.parse_args()
    client=MachineClient(args.url,Inbox(args.db),args.device_id)
    while True:
        try:
            n=client.receive(stream=not args.once)
            print("received",n,flush=True)
            if args.once:
                return
            if not n:
                time.sleep(.25)
        except (OSError,URLError,ValueError) as exc:
            if args.once:
                raise
            print("machine feed:",exc,flush=True)
            time.sleep(1)

if __name__=="__main__":
    main()
