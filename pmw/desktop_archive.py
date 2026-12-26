"""Indexed desktop event projection over the durable machine inbox."""
import hashlib
import json
from contextlib import closing
from protocol.framing import decode
from .audio_archive import inspect_event, wav_bytes, presentation_pcm

class DesktopArchive:
    def __init__(self,inbox):
        self.inbox=inbox
        with closing(inbox.connect()) as db,db:
            db.execute("CREATE TABLE IF NOT EXISTS desktop_events (id TEXT PRIMARY KEY, source TEXT, archive TEXT, boot TEXT, event TEXT, last_cursor INTEGER, frequency INTEGER, kind TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS desktop_event_records (id TEXT, cursor INTEGER, PRIMARY KEY(id,cursor))")
            db.execute("CREATE TABLE IF NOT EXISTS desktop_checkpoints (source TEXT, archive TEXT, cursor INTEGER, PRIMARY KEY(source,archive))")
    def refresh(self):
        with closing(self.inbox.connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            sources=db.execute("SELECT source,archive FROM sources").fetchall()
            for source,archive in sources:
                old=db.execute("SELECT cursor FROM desktop_checkpoints WHERE source=? AND archive=?",(source,archive)).fetchone()
                cursor=old[0] if old else 0
                for seq,frame in db.execute("SELECT cursor,frame FROM records WHERE source=? AND archive=? AND cursor>? ORDER BY cursor LIMIT 512",(source,archive,cursor)):
                    h,_=decode(frame)
                    cursor=seq
                    boot,event=h.get("boot_id"),h.get("event_id")
                    if not all(isinstance(v,str) and 0<len(v)<=256 for v in (boot,event)):
                        continue
                    if h.get("device_id")!=source or type(h.get("frequency_hz")) is not int:
                        continue
                    kind=h.get("type")
                    if kind not in ("EVENT_START","AUDIO","EVENT_END","GAP","DATA"):
                        continue
                    ident=hashlib.sha256(json.dumps([source,archive,boot,event],ensure_ascii=False).encode()).hexdigest()
                    db.execute("INSERT INTO desktop_events VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET last_cursor=excluded.last_cursor",(ident,source,archive,boot,event,seq,h["frequency_hz"],"DATA" if kind=="DATA" else "VOICE"))
                    db.execute("INSERT OR IGNORE INTO desktop_event_records VALUES (?,?)",(ident,seq))
                db.execute("INSERT INTO desktop_checkpoints VALUES (?,?,?) ON CONFLICT(source,archive) DO UPDATE SET cursor=excluded.cursor",(source,archive,cursor))
    def records(self,ident):
        with closing(self.inbox.connect()) as db:
            rows=db.execute("SELECT r.frame FROM desktop_events e JOIN desktop_event_records x ON x.id=e.id JOIN records r ON r.source=e.source AND r.archive=e.archive AND r.cursor=x.cursor WHERE e.id=? ORDER BY r.cursor",(ident,))
            result=[];size=0
            for frame, in rows:
                size+=len(frame)
                if size>24*1024*1024 or len(result)>=10000:
                    raise ValueError("event exceeds read budget")
                result.append(decode(frame))
            return result
    def list(self,frequency=None,limit=50):
        if not 1<=limit<=100:
            raise ValueError("invalid limit")
        self.refresh()
        with closing(self.inbox.connect()) as db:
            rows=db.execute("SELECT id,kind FROM desktop_events WHERE (? IS NULL OR frequency=?) ORDER BY rowid DESC LIMIT ?",(frequency,frequency,limit)).fetchall()
        result=[]
        for ident,kind in rows:
            try:
                records=self.records(ident)
            except ValueError:
                continue
            if not records:continue
            if kind=="DATA":
                h,p=records[0]
                summary={k:h.get(k) for k in ("frequency_hz","device_id","boot_id","event_id","start_utc","channel","channel_label","plan_id","format","integrity_valid")}
                summary.update(status="validated" if h.get("integrity_valid") is True else "unverified",playable=False,duration_ms=None)
            else:
                summary,_=inspect_event(records)
            summary.update(id=ident,kind=kind,simulated=any(h.get("simulated") is True for h,p in records))
            result.append(summary)
        return result
    def recorded_frequencies(self):
        """Discover archive-only frequencies without interpreting device-local route IDs."""
        self.refresh()
        with closing(self.inbox.connect()) as db:
            return [(frequency,bool(voice)) for frequency,voice in db.execute(
                "SELECT frequency,MAX(kind='VOICE') FROM desktop_events "
                "WHERE frequency>0 GROUP BY frequency ORDER BY frequency"
            )]
    def history(self,frequency,anchor=None,direction="latest"):
        """Navigate playable voice events by stable identity, not a sliding recent list."""
        if type(frequency) is not int or frequency<=0 or direction not in ("latest","older","newer","current"):
            raise ValueError("invalid history query")
        if direction!="latest" and not anchor:
            raise ValueError("anchor required")
        self.refresh()
        with closing(self.inbox.connect()) as db:
            if direction=="latest":
                rows=db.execute("SELECT id FROM desktop_events WHERE frequency=? AND kind='VOICE' ORDER BY rowid DESC",(frequency,)).fetchall()
            else:
                row=db.execute("SELECT rowid FROM desktop_events WHERE id=? AND frequency=? AND kind='VOICE'",(anchor,frequency)).fetchone()
                if not row:
                    raise ValueError("unknown history anchor")
                op,order={"older":("<","DESC"),"newer":(">","ASC"),"current":("=","ASC")}[direction]
                rows=db.execute(f"SELECT id FROM desktop_events WHERE frequency=? AND kind='VOICE' AND rowid {op} ? ORDER BY rowid {order}",(frequency,row[0])).fetchall()
        for ident, in rows:
            try:
                records=self.records(ident)
                summary,_=inspect_event(records)
            except ValueError:
                continue
            if summary and summary["playable"]:
                return dict(summary,id=ident,simulated=any(h.get("simulated") is True for h,p in records))
        return None

    def activity(self):
        """Latest received event per source/frequency; not a calibrated RF metric."""
        self.refresh()
        with closing(self.inbox.connect()) as db:
            rows=db.execute("""SELECT e.id,e.source,e.frequency,e.kind,r.frame
                FROM desktop_events e JOIN records r ON r.source=e.source
                AND r.archive=e.archive AND r.cursor=e.last_cursor
                WHERE e.rowid=(SELECT MAX(x.rowid) FROM desktop_events x
                  WHERE x.source=e.source AND x.frequency=e.frequency)
                ORDER BY e.frequency,e.source""").fetchall()
        result=[]
        for ident,source,freq,kind,frame in rows:
            h,_=decode(frame)
            result.append(dict(id=ident,source=source,frequency_hz=freq,
                state="receiving" if h.get("type") in ("EVENT_START","AUDIO") else
                    "gap" if h.get("type")=="GAP" or h.get("reason")=="gap" else "recorded",
                utc=h.get("start_utc"),simulated=h.get("simulated") is True,
                signal_dbfs=h.get("signal_dbfs"),noise_dbfs=h.get("noise_dbfs"),
                snr_db=h.get("snr_db")))
        return result

    def boundary(self):
        # Exclude all records already durably present, even if projection lags.
        with closing(self.inbox.connect()) as db:
            return [dict(source=s,archive=a,cursor=c) for s,a,c in db.execute("SELECT source,archive,cursor FROM sources")]

    def arrivals(self,after=0,limit=100):
        if not 0<=after or not 1<=limit<=100:
            raise ValueError("invalid arrival cursor")
        self.refresh()
        with closing(self.inbox.connect()) as db:
            rows=db.execute("SELECT rowid,id,source,archive,frequency,kind FROM desktop_events WHERE rowid>? ORDER BY rowid LIMIT ?",(after,limit)).fetchall()
            result=[]
            for ordinal,ident,source,archive,frequency,kind in rows:
                first=db.execute("SELECT MIN(cursor) FROM desktop_event_records WHERE id=?",(ident,)).fetchone()[0]
                result.append(dict(ordinal=ordinal,id=ident,source=source,archive=archive,frequency_hz=frequency,kind=kind,first_cursor=first))
            return result

    def playback(self,ident,after=0):
        # Sequence-addressed growing recording, bounded response per poll.
        if not 0<=after<=10000:
            raise ValueError("invalid sequence")
        self.refresh()
        records=self.records(ident)
        if not records:return None
        summary,_=inspect_event(records)
        if summary["status"]=="incomplete":
            return dict(state="error",reason="incomplete recording",next=after,pcm_hex="")
        if records[0][0].get("type")!="EVENT_START":
            return dict(state="error",reason="not voice",next=after,pcm_hex="")
        parts=[];size=0;pos=after
        for h,p in records[after:]:
            if h["type"]=="AUDIO":
                if size+len(p)>65536:break
                parts.append(p);size+=len(p)
            pos+=1
        return dict(state="end" if pos==len(records) and summary["status"] in ("complete","gap") else "open",
                    gap=summary["status"]=="gap",next=pos,pcm_hex=b"".join(parts).hex(),
                    summary=summary)

    def audio(self,ident,presentation=False):
        records=self.records(ident)
        if not records:return None
        summary,pcm=inspect_event(records,True)
        if pcm is None:raise ValueError("event not playable")
        return wav_bytes(presentation_pcm(pcm,summary) if presentation else pcm)
    def health(self):
        with closing(self.inbox.connect()) as db:
            return dict(sources=[dict(device_id=s,archive_id=a,cursor=c) for s,a,c in db.execute("SELECT source,archive,cursor FROM sources")],lost_records=db.execute("SELECT COALESCE(SUM(last_cursor-first_cursor+1),0) FROM losses").fetchone()[0])
