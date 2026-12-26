"""Receive-only AIS target cache. Input is CRC-verified, MSB-first AIS payload."""
from collections import OrderedDict, deque, Counter
import threading
import time
from .time_sync import utc_ms, stamp

AIS_TEXT="@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_ !\"#$%&'()*+,-./0123456789:;<=>?"
MAX_BITS=1008
POSITION_TYPES={1,2,3,18,19}
STATIC_TYPES={5,24}
EXPECTED={1:168,2:168,3:168,18:168,19:312,5:424}

class Bits:
    def __init__(self,data,length):
        if type(length) is not int or not 38<=length<=MAX_BITS or len(data)!=(length+7)//8:
            raise ValueError("invalid AIS payload length")
        self.value=int.from_bytes(data,"big");self.total=len(data)*8;self.length=length
    def u(self,start,count):
        if start+count>self.length:raise ValueError("truncated AIS field")
        return (self.value>>(self.total-start-count))&((1<<count)-1)
    def signed(self,start,count):
        n=self.u(start,count)
        return n-(1<<count) if n&(1<<(count-1)) else n
    def text(self,start,count):
        return "".join(AIS_TEXT[self.u(i,6)] for i in range(start,start+count,6)).rstrip("@ ").replace("@"," ").strip()

def decode(payload,length):
    b=Bits(payload,length);kind=b.u(0,6);mmsi=b.u(8,30)
    if kind not in POSITION_TYPES|STATIC_TYPES:return kind,None
    if not 1<=mmsi<=999999999:raise ValueError("invalid MMSI")
    if kind in EXPECTED and length!=EXPECTED[kind]:raise ValueError("unexpected AIS message size")
    d={"mmsi":f"{mmsi:09d}","id":f"{mmsi:09d}","message_type":kind}
    if kind in POSITION_TYPES:
        a=kind in (1,2,3)
        lon=b.signed(61 if a else 57,28);lat=b.signed(89 if a else 85,27)
        d["position"]={"lat":lat/600000,"lon":lon/600000} if abs(lat)<=54_000_000 and abs(lon)<=108_000_000 else None
        sog=b.u(50 if a else 46,10);cog=b.u(116 if a else 112,12);heading=b.u(128 if a else 124,9)
        d.update(sog=sog/10 if sog<1023 else None,sog_at_least=sog==1022,
                 cog=cog/10 if cog<3600 else None,heading=heading if heading<360 else None,
                 second=b.u(137 if a else 133,6))
        if d["second"]>=60:d["second"]=None
        if a:d["nav_status"]=b.u(38,4)
        if kind==19:d.update(name=b.text(143,120),ship_type=b.u(263,8))
    elif kind==5:
        d.update(callsign=b.text(70,42),name=b.text(112,120),ship_type=b.u(232,8),destination=b.text(302,120))
    elif kind==24:
        part=b.u(38,2)
        if part==0 and length==160:d["name"]=b.text(40,120)
        elif part==1 and length==168:d.update(ship_type=b.u(40,8),callsign=b.text(90,42))
        else:raise ValueError("invalid AIS 24 part/length")
    return kind,d

class AISTargetStore:
    """Bounded RAM-only recent frames and MMSI cache. No own position or UTC invented."""
    def __init__(self,enabled=True,capacity=512,raw_capacity=128,stale_seconds=180,expire_seconds=1800,clock=time.monotonic):
        if not 1<=capacity<=1024 or not 1<=raw_capacity<=256 or not 0<stale_seconds<=expire_seconds:
            raise ValueError("invalid AIS cache bounds")
        self.enabled=enabled;self.capacity=capacity;self.stale=stale_seconds;self.expire=expire_seconds;self.clock=clock
        self.lock=threading.Lock();self._targets=OrderedDict();self._raw=deque(maxlen=raw_capacity)
        self.counts=Counter();self._last=None;self._time_samples=deque(maxlen=16)
    def _expire(self,now):
        while self._targets and now-next(iter(self._targets.values()))["_seen"]>self.expire:
            self._targets.popitem(last=False);self.counts["expired"]+=1
    def accept(self,payload,bit_length,frequency_hz):
        """Decoder calls after CRC success. Return True if target updated."""
        if not self.enabled:return False
        if not isinstance(payload,(bytes,bytearray,memoryview)) or type(bit_length) is not int or not 1<=bit_length<=MAX_BITS or len(payload)!=(bit_length+7)//8 or frequency_hz not in (161975000,162025000):
            with self.lock:self.counts["malformed"]+=1
            return False
        payload=bytes(payload);now=self.clock();kind=payload[0]>>2 if bit_length>=6 else None
        time_sample=None
        if kind in (4,11) and bit_length==168:
            try:
                b=Bits(payload,bit_length);mmsi=b.u(8,30)
                if mmsi:
                    t=utc_ms(b.u(38,14),b.u(52,4),b.u(56,5),b.u(61,5),b.u(66,6),b.u(72,6))
                    time_sample=stamp(t,"ais",f"{mmsi:09d}",kind)
            except ValueError:pass
        try:kind,data=decode(payload,bit_length);valid=True
        except ValueError:data=None;valid=False
        with self.lock:
            self.counts["crc_valid"]+=1;self.counts[f"type_{kind}"]+=1
            self.counts["ais1" if frequency_hz==161975000 else "ais2"]+=1
            self._last=now
            if time_sample is not None:self._time_samples.append(time_sample)
            self._raw.append(dict(message_type=kind,frequency_hz=frequency_hz,bit_length=bit_length,payload_hex=payload.hex(),_seen=now))
            if not valid:self.counts["malformed"]+=1;return False
            if data is None:self.counts["unknown_type"]+=1;return False
            self._expire(now)
            key=data["mmsi"];row=self._targets.pop(key,{})
            if len(self._targets)>=self.capacity:self._targets.popitem(last=False);self.counts["evicted"]+=1
            if kind in POSITION_TYPES:
                row.pop("nav_status",None);row["_position_seen"]=now
            row.update(data,frequency_hz=frequency_hz,_seen=now)
            self._targets[key]=row;self.counts["target_updates"]+=1
            return True
    def targets(self):
        now=self.clock()
        with self.lock:
            self._expire(now);rows=[dict(row) for row in reversed(self._targets.values())]
        for row in rows:
            seen=row.pop("_seen");position_seen=row.pop("_position_seen",None)
            row["age_seconds"]=round(max(0,now-seen),1)
            row["position_age_seconds"]=round(max(0,now-position_seen),1) if position_seen is not None else None
            row["stale"]=row.get("position") is None or row["position_age_seconds"] is None or row["position_age_seconds"]>self.stale
            row["position"]=dict(row["position"]) if row.get("position") is not None else None
            row["utc_synchronised"]=False
        return rows
    def raw_frames(self):
        now=self.clock()
        with self.lock:frames=[dict(row) for row in reversed(self._raw)]
        for row in frames:
            row["age_seconds"]=round(max(0,now-row.pop("_seen")),1);row["utc_synchronised"]=False
        return frames
    def health(self):
        now=self.clock()
        with self.lock:
            self._expire(now)
            counts=dict(self.counts)
            age=None if self._last is None else round(max(0,now-self._last),1)
            time_samples=[dict(x) for x in self._time_samples]
            counts.update(targets=len(self._targets),recent_frames=len(self._raw),last_valid_age_seconds=age,utc_synchronised=False)
        return dict(ais="not_connected" if not self.enabled else "receiving" if age is not None and age<=60 else "waiting_signal",
                    ais_stats=counts,ais_time_samples=time_samples)
