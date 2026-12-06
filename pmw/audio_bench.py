"""Deterministic audible desktop bench: three overlapping synthetic transmissions."""
import argparse
import math
import struct
import time
import uuid
from pathlib import Path
from .desktop_inbox import Inbox

RATE=16000
BLOCK=1600
# channel, physical frequency, start in 100 ms ticks, duration, audio tone
SCENARIO=(("16",156800000,0,80,440),("13",156650000,30,60,660),("72",156625000,50,70,880))

def blocks(boot,source="bench"):
    cursor=0
    for tick in range(121):
        records=[]
        for ch,freq,start,length,tone in SCENARIO:
            rel=tick-start
            if not 0<=rel<=length:continue
            base=dict(protocol_version=1,device_id=source,boot_id=boot,event_id=ch,
                      frequency_hz=freq,channel=ch,modulation="NFM",simulated=True,
                      start_utc=None,clock_synchronized=False)
            def record(kind,seq,index,payload=b"",**extra):
                nonlocal cursor
                cursor+=1
                return dict(base,type=kind,sequence=seq,cursor=cursor,
                            monotonic_sample_index=index,**extra),payload
            if rel==0:records.append(record("EVENT_START",0,start*BLOCK))
            if rel<length:
                pcm=struct.pack("<"+"h"*BLOCK,*(int(6000*math.sin(2*math.pi*tone*(rel*BLOCK+i)/RATE)) for i in range(BLOCK)))
                records.append(record("AUDIO",rel+1,tick*BLOCK,pcm,codec="pcm_s16le",sample_rate_hz=RATE,channels=1))
            else:
                records.append(record("EVENT_END",length+1,tick*BLOCK,sample_count=length*BLOCK,reason="squelch"))
        yield tick,records

def run(inbox,delay=5,clock=time.monotonic,sleep=time.sleep):
    boot=uuid.uuid4().hex
    start=clock()+delay
    for tick,records in blocks(boot):
        sleep(max(0,start+tick/10-clock()))
        if records:inbox.commit("bench",boot,records)
    return boot

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--inbox",default="data/bench-inbox.sqlite")
    p.add_argument("--delay",type=float,default=5)
    a=p.parse_args()
    if not 0<=a.delay<=60:p.error("delay must be 0..60 seconds")
    Path(a.inbox).parent.mkdir(parents=True,exist_ok=True)
    print("SYNTHETIC tones: CH16 440 Hz, CH13 660 Hz, CH72 880 Hz",flush=True)
    run(Inbox(a.inbox),a.delay)
    print("Synthetic reception complete; archive retained.",flush=True)
if __name__=="__main__":main()
