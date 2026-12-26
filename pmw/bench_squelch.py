"""Experimental ARM voice gate from explicitly known-quiet calibration."""
from collections import deque
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from statistics import median_low
from threading import Lock

# Power ratios in half-units; 3 retains exact 4x/2x.
OPEN2=(0,4,6,8,12,16,24,32,48,64)


def quiet_floor(samples):
    """Call only on operator-verified quiet, gain-matched metric windows."""
    powers=list(samples)
    if not 50 <= len(powers) <= 500 or any(type(p) is not int or not 0<p<2**58 for p in powers):
        raise ValueError("need 50–500 positive quiet power metrics")
    floor=median_low(powers)
    if floor>=2**56:
        raise ValueError("quiet floor exceeds usable bench gate range")
    return floor


class BenchSquelch:
    def __init__(self, config, calibration, persistence=None):
        if calibration.get("plan_id") != config["plan_id"]:
            raise ValueError("quiet calibration plan mismatch")
        self.hop=config["hop"]
        self.plan_id=config["plan_id"]
        self.persistence=persistence
        self.settings_note=None
        values=calibration.get("quiet_power_sum",{})
        self.states={}
        self.voice={}
        self._settings=(3,{})
        self._settings_lock=Lock()
        self._seen_level={}
        for ch,route in enumerate(config["routes"]):
            if route["kind"]=="voice":
                self.voice[route["frequency_hz"]]=ch
                floor=values.get(str(route["frequency_hz"]))
                if floor is not None and (type(floor) is not int or not 0<floor<2**56):
                    raise ValueError("invalid quiet calibration floor")
                if floor is not None:
                    self.states[ch]=[floor,False,False,0,deque()]

        if persistence is not None:
            try:
                with persistence.open("rb") as f:
                    data=json.loads(f.read(8193))
                level,entries=data["global"],data["override_hz"]
                if data["plan_id"]!=self.plan_id or type(level) is not int or not 0<=level<=9 or not isinstance(entries,dict):
                    raise ValueError("stored SQL settings invalid or plan changed")
                restored={}
                for f,n in entries.items():
                    if not f.isdecimal() or int(f) not in self.voice or type(n) is not int or not 0<=n<=9:
                        raise ValueError("stored voice override invalid")
                    restored[self.voice[int(f)]]=n
                self._settings=(level,restored)
            except FileNotFoundError:
                pass
            except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError):
                self.settings_note="stored settings rejected; defaults restored"

    def _save(self, level, overrides):
        if self.persistence is None:
            return
        data={"plan_id":self.plan_id,"global":level,"override_hz":{
            str(f):overrides[ch] for f,ch in self.voice.items() if ch in overrides}}
        name=None
        try:
            with NamedTemporaryFile(mode="w",dir=self.persistence.parent,delete=False) as out:
                name=out.name
                json.dump(data,out,separators=(",",":"))
            os.replace(name,self.persistence)
        except OSError as exc:
            if name is not None:
                Path(name).unlink(missing_ok=True)
            raise ValueError("could not save RAM SQL settings") from exc

    def settings(self, change=None):
        with self._settings_lock:
            level, overrides=self._settings
            if change is not None:
                if not isinstance(change,dict):
                    raise ValueError("invalid squelch settings")
                if set(change)=={"global"}:
                    n=change["global"]
                    if type(n) is not int or not 0<=n<=9:
                        raise ValueError("global SQL must be 0–9")
                    level=n
                elif set(change)=={"frequency_hz","override"}:
                    f,n=change["frequency_hz"],change["override"]
                    if type(f) is not int or f not in self.voice:
                        raise ValueError("not a configured voice frequency")
                    if n is not None and (type(n) is not int or not 0<=n<=9):
                        raise ValueError("override must be null or 0–9")
                    overrides=overrides.copy()
                    if n is None:
                        overrides.pop(self.voice[f],None)
                    else:
                        overrides[self.voice[f]]=n
                else:
                    raise ValueError("invalid squelch settings")
                self._save(level,overrides)
                self.settings_note=None
                self._settings=(level,overrides)
            rows={}
            for f,ch in self.voice.items():
                n=overrides.get(ch,level)
                st=self.states.get(ch)
                qualified=bool(st and n and OPEN2[n]*st[0]<2**59)
                rows[str(f)]=dict(override=overrides.get(ch),effective=n,
                    calibrated=st is not None,qualified=qualified,
                    fail_open=(n!=0 and not qualified))
            return {"global":level,"voice":rows,"enabled":True,"note":self.settings_note}

    def health_summary(self):
        # Floors/voice map are fixed at construction, settings replaced atomically.
        # Avoid taking the settings write lock on the independent health endpoint.
        level,overrides=self._settings
        calibrated=qualified=fail_open=0
        for ch in self.voice.values():
            n=overrides.get(ch,level)
            st=self.states.get(ch)
            good=bool(st and n and OPEN2[n]*st[0]<2**59)
            calibrated+=st is not None
            qualified+=good
            fail_open+=bool(n and not good)
        return dict(enabled=True,global_level=level,note=self.settings_note,
                    calibrated=calibrated,qualified=qualified,
                    fail_open=fail_open,overrides=len(overrides))

    def metric(self,ch,frame,power,flags):
        st=self.states.get(ch)
        if st is None or not flags&16 or flags&8:
            return None
        floor,active,_,quiet,edges=st
        default,overrides=self._settings
        level=overrides.get(ch,default)
        if self._seen_level.get(ch)!=level:
            self._seen_level[ch]=level
            quiet=0
        ratio=OPEN2[level]
        if level==0 or ratio*floor>=2**59 or 2*power>=ratio*floor:
            st[3]=0
            next_active=True
        elif active and 4*power<=ratio*floor:
            st[3]=quiet+1
            next_active=st[3]<5
        else:
            st[3]=0
            next_active=active
        if next_active!=active:
            st[1]=next_active
            edges.append(((8*(frame//self.hop)+24)//25,next_active))
            if len(edges)>512:
                raise ValueError("bench squelch PCM watermark stalled")
        return next_active

    def pcm(self,ch,index,payload,raw_active,emit):
        st=self.states.get(ch)
        if st is None:
            emit(ch,index,payload,True)  # No calibrated floor: do not mute.
            return
        edges=st[4]
        end=index+len(payload)//2
        offset=0
        while edges and edges[0][0]<end:
            edge,active=edges.popleft()
            take=max(offset,edge-index)
            if take>offset:
                emit(ch,index+offset,payload[2*offset:2*take],st[2])
            st[2]=active
            offset=take
        if index+offset<end:
            emit(ch,index+offset,payload[2*offset:],st[2])


def ram_settings_path(path):
    if path is None:
        return None
    path=Path(path)
    parent=path.parent.resolve(strict=True)
    if parent not in (Path("/run/pmw-bench"),Path("/mnt/pmw-bench")) or path.is_symlink():
        raise ValueError("SQL settings path must be a regular file in bench RAM storage")
    target=parent/path.name
    mounts=[]
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        left,right=line.split(" - ",1)
        mount=Path(left.split()[4])
        if target.is_relative_to(mount):
            mounts.append((len(mount.parts),right.split()[0]))
    if not mounts or max(mounts)[1] not in ("tmpfs","ramfs","rootfs"):
        raise ValueError("SQL settings path is not on RAM storage")
    return target


def calibration_from_pages(stream, config, windows=50):
    from .dma_batch import compact_page_blocks
    from .dma_pages import DMAPageReader
    voice={i:[] for i,r in enumerate(config["routes"]) if r["kind"]=="voice"}
    if not voice or not 50<=windows<=500:
        raise ValueError("calibration requires voice routes and 50–500 windows")
    hop=config["hop"]
    for row in compact_page_blocks(DMAPageReader(stream).payloads()):
        kind,ch,frame=row[:3]
        if kind!=3:
            continue
        if row[-1]&8 or not row[-1]&16:
            raise ValueError("calibration metric discontinuity")
        if ch in voice and len(voice[ch])<windows:
            if frame!=(499+500*len(voice[ch]))*hop:
                raise ValueError("calibration metric frame discontinuity")
            voice[ch].append(row[3])
        if all(len(x)==windows for x in voice.values()):
            return dict(plan_id=config["plan_id"],quiet_power_sum={
                str(config["routes"][ch]["frequency_hz"]):quiet_floor(samples)
                for ch,samples in voice.items()})
    raise ValueError("insufficient confirmed quiet metric windows")


def main():
    import argparse
    import json
    from pathlib import Path
    from .plan_builder import build, factory_request
    p=argparse.ArgumentParser(description="Build bench calibration from a fresh-epoch known-quiet PMD1 capture at matching gain.")
    p.add_argument("capture",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--plan",type=Path)
    p.add_argument("--confirm-known-quiet",action="store_true")
    a=p.parse_args()
    if not a.confirm_known_quiet:
        p.error("the capture must be independently confirmed quiet; power alone cannot prove this")
    req=json.loads(a.plan.read_text()) if a.plan else factory_request(standard_capacity=30)
    config=build(req,allow_extended_tuning=True,standard_capacity=30)
    with a.capture.open("rb",buffering=0) as f:
        calibration=calibration_from_pages(f,config)
    with a.output.open("x") as f:
        json.dump(calibration,f,indent=2)
        f.write("\n")


if __name__=="__main__":
    main()
