"""Bounded durable PMW1 receiver log, independent of HTTP clients.

Reference implementation for host tests; storage must be explicitly configured.
Quota counts encoded records, not filesystem allocation.
"""
import json
import os
import shutil
from datetime import datetime, timezone
import sqlite3
import uuid
from pathlib import Path
from contextlib import closing
from time import monotonic, monotonic_ns, thread_time_ns
from threading import Lock, Thread
from protocol.framing import encode, decode

class CursorExpired(ValueError):
    def __init__(self, floor):
        super().__init__("receiver cursor expired")
        self.floor = floor

class ReceiverLog:
    def __init__(self, path, quota_bytes, physical_limit=None, reserve_bytes=0):
        if type(quota_bytes) is not int or quota_bytes <= 0:
            raise ValueError("invalid quota")
        if physical_limit is not None and (type(physical_limit) is not int or physical_limit<1024*1024):
            raise ValueError('physical limit must be at least 1 MiB')
        if type(reserve_bytes) is not int or reserve_bytes<0:
            raise ValueError('invalid storage reserve')
        self.physical_limit=physical_limit
        self.reserve_bytes=reserve_bytes
        self.path = str(path)
        self._read_uri=Path(self.path).absolute().as_uri()+"?mode=ro"
        self.quota_bytes = quota_bytes
        self._bounds_cache_lock = Lock()
        self._bounds_cache = None
        with closing(self.connect()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS receiver_log (cursor INTEGER PRIMARY KEY AUTOINCREMENT, frequency_hz INTEGER NOT NULL, event_id TEXT NOT NULL, record BLOB NOT NULL, size INTEGER NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS receiver_frequency ON receiver_log(frequency_hz,cursor)")
            db.execute("CREATE INDEX IF NOT EXISTS receiver_event ON receiver_log(event_id,cursor)")
            db.execute("CREATE TABLE IF NOT EXISTS receiver_starts (cursor INTEGER PRIMARY KEY, event_id TEXT NOT NULL, frequency_hz INTEGER NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS receiver_starts_frequency ON receiver_starts(frequency_hz,cursor)")
            db.execute("CREATE TABLE IF NOT EXISTS receiver_index_state (singleton INTEGER PRIMARY KEY, ready INTEGER NOT NULL)")
            if not db.execute("SELECT ready FROM receiver_index_state WHERE singleton=1").fetchone():
                for cursor,frame in db.execute("SELECT cursor,record FROM receiver_log ORDER BY cursor"):
                    h,_=decode(frame)
                    if h.get("type")=="EVENT_START":db.execute("INSERT OR IGNORE INTO receiver_starts VALUES (?,?,?)",(cursor,h["event_id"],h["frequency_hz"]))
                db.execute("INSERT INTO receiver_index_state VALUES (1,1)")
            db.execute("CREATE TABLE IF NOT EXISTS receiver_state (singleton INTEGER PRIMARY KEY CHECK(singleton=1), floor INTEGER NOT NULL, used INTEGER NOT NULL)")
            db.execute("INSERT OR IGNORE INTO receiver_state VALUES (1,0,0)")
            db.execute("CREATE TABLE IF NOT EXISTS archive_identity (singleton INTEGER PRIMARY KEY CHECK(singleton=1), archive_id TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO archive_identity VALUES (1,?)",(uuid.uuid4().hex,))
            self.archive_id=db.execute("SELECT archive_id FROM archive_identity").fetchone()[0]
            db.execute("CREATE TABLE IF NOT EXISTS channel_activity (frequency_hz INTEGER PRIMARY KEY, last_cursor INTEGER NOT NULL, received_utc TEXT, last_event TEXT NOT NULL)")
            db.execute("BEGIN IMMEDIATE") if not db.in_transaction else None
            floor, used = self._evict(db)
            latest=db.execute("SELECT COALESCE(MAX(cursor),?) FROM receiver_log",(floor,)).fetchone()[0]
        self._publish_bounds(floor,latest,used)

    def connect(self):
        db=sqlite3.connect(self.path,timeout=5)
        if self.physical_limit is not None:
            page=db.execute("PRAGMA page_size").fetchone()[0]
            # Bound main database allocation; WAL remains a separate budget.
            db.execute("PRAGMA max_page_count="+str(self.physical_limit//page))
            db.execute("PRAGMA wal_autocheckpoint=64")
            db.execute("PRAGMA journal_size_limit=262144")
        return db

    def connect_read(self):
        """Read-only WAL connection; do not run writer setup PRAGMAs.
        Bound lock waits for UI/monitor requests independently of the writer."""
        db=sqlite3.connect(self._read_uri,uri=True,timeout=0.25)
        try:
            db.execute("PRAGMA query_only=ON")
        except BaseException:
            db.close();raise
        return db

    def storage(self):
        sizes={}
        for name,suffix in (("database_bytes",""),("wal_bytes","-wal"),("shm_bytes","-shm")):
            try:sizes[name]=os.path.getsize(self.path+suffix)
            except FileNotFoundError:sizes[name]=0
        total=sum(sizes.values())
        free=shutil.disk_usage(os.path.dirname(os.path.abspath(self.path))).free
        return dict(**sizes,total_bytes=total,filesystem_free_bytes=free,
                    physical_limit_bytes=self.physical_limit,reserve_bytes=self.reserve_bytes,
                    pressure=(self.physical_limit is not None and total>=self.physical_limit) or free<self.reserve_bytes)

    def _storage_guard(self, db=None):
        if self.physical_limit is None and not self.reserve_bytes:return
        state=self.storage()
        if state["pressure"]:
            if db is None:
                with closing(self.connect()) as checkpoint:
                    checkpoint.execute("PRAGMA wal_checkpoint(PASSIVE)")
            else:
                db.execute("PRAGMA wal_checkpoint(PASSIVE)")
            state=self.storage()
        if state["pressure"]:
            raise OSError("receiver archive storage budget exhausted; recording stopped")

    def _evict(self, db):
        floor, used = db.execute("SELECT floor,used FROM receiver_state").fetchone()
        while used > self.quota_bytes:
            row = db.execute("SELECT cursor,size FROM receiver_log ORDER BY cursor LIMIT 1").fetchone()
            if row is None:
                raise RuntimeError("archive accounting mismatch")
            cursor, size = row
            db.execute("DELETE FROM receiver_log WHERE cursor=?",(cursor,))
            db.execute("DELETE FROM receiver_starts WHERE cursor=?",(cursor,))
            floor, used = cursor, used-size
        db.execute("UPDATE receiver_state SET floor=?,used=?",(floor,used))
        return floor,used

    def _publish_bounds(self,floor,latest,used):
        # Only writers and the background monitor contend on this tiny lock.
        # A request loads the immutable reference without taking any lock.
        with self._bounds_cache_lock:
            previous=self._bounds_cache
            if previous is None or (floor>=previous[1] and latest>=previous[2]):
                self._bounds_cache=(monotonic_ns(),floor,latest,used)

    def cached_bounds(self):
        stamp,floor,latest,used=self._bounds_cache
        age=max(0,(monotonic_ns()-stamp)//1_000_000)
        return dict(floor=floor,latest=latest,used_bytes=used,quota_bytes=self.quota_bytes),age

    def refresh_cached_bounds(self):
        # Independent, read-only snapshot with no write-side PRAGMAs or
        # wait on the writer. WAL permits this even while a commit is pending.
        with closing(self.connect_read()) as db,db:
            db.execute("BEGIN")
            row=db.execute("""SELECT floor,COALESCE((SELECT MAX(cursor) FROM receiver_log),floor),used
                              FROM receiver_state WHERE singleton=1""").fetchone()
        if row is not None:
            self._publish_bounds(*row)

    def start_bounds_monitor(self, stop_event, interval=1):
        """One low-rate background refresh for idle or cross-process writers."""
        def run():
            while not stop_event.wait(interval):
                if self.cached_bounds()[1]<int(interval*1000):
                    continue
                try:
                    self.refresh_cached_bounds()
                except (sqlite3.Error,OSError):
                    pass  # Keep the last authoritative result; age will grow.
        monitor=Thread(target=run,name="pmw-health-bounds",daemon=True)
        monitor.start()
        return monitor

    def ingest_writer(self):
        return IngestWriter(self)

    def append(self, header, payload=b""):
        frequency = header["frequency_hz"]
        event_id = header["event_id"]
        if type(frequency) is not int or frequency <= 0 or not isinstance(event_id,str) or not event_id:
            raise ValueError("invalid channel or event")
        if "cursor" in header:
            raise ValueError("cursor is receiver assigned")
        self._storage_guard()
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute("INSERT INTO receiver_log(frequency_hz,event_id,record,size) VALUES(?,?,?,0)",(frequency,event_id,b"")).lastrowid
            frame = encode(dict(header,cursor=cursor),payload)
            if len(frame)>self.quota_bytes:
                raise ValueError("record exceeds archive quota")
            db.execute("UPDATE receiver_log SET record=?,size=? WHERE cursor=?",(frame,len(frame),cursor))
            db.execute("UPDATE receiver_state SET used=used+?",(len(frame),))
            if header.get("type")=="EVENT_START":
                db.execute("INSERT INTO receiver_starts VALUES (?,?,?)",(cursor,event_id,frequency))
            if header.get("type") in ("EVENT_START","EVENT_END","DATA") and (header.get("type")!="DATA" or header.get("integrity_valid") is True):
                db.execute("INSERT INTO channel_activity VALUES (?,?,?,?) ON CONFLICT(frequency_hz) DO UPDATE SET last_cursor=excluded.last_cursor,received_utc=excluded.received_utc,last_event=excluded.last_event", (frequency,cursor,datetime.now(timezone.utc).isoformat(),event_id))
            floor,used=self._evict(db)
        self._publish_bounds(floor,cursor,used)
        return cursor

    def bounds(self):
        with closing(self.connect_read()) as db, db:
            db.execute("BEGIN")
            floor,used=db.execute("SELECT floor,used FROM receiver_state").fetchone()
            latest=db.execute("SELECT COALESCE(MAX(cursor),?) FROM receiver_log",(floor,)).fetchone()[0]
            return dict(floor=floor,latest=latest,used_bytes=used,quota_bytes=self.quota_bytes)

    def read(self, after=0, limit=100, max_bytes=2*1024*1024):
        if type(after) is not int or after<0 or type(limit) is not int or not 1<=limit<=1000:
            raise ValueError("invalid cursor or limit")
        if type(max_bytes) is not int or max_bytes<1:
            raise ValueError("invalid byte budget")
        with closing(self.connect_read()) as db, db:
            db.execute("BEGIN")
            floor=db.execute("SELECT floor FROM receiver_state").fetchone()[0]
            if after<floor:
                raise CursorExpired(floor)
            rows=[]
            used=0
            for c,frame in db.execute("SELECT cursor,record FROM receiver_log WHERE cursor>? ORDER BY cursor LIMIT ?",(after,limit)):
                if rows and used+len(frame)>max_bytes:
                    break
                rows.append((c,bytes(frame)))
                used+=len(frame)
            return rows

    def event_starts(self,after,limit=100):
        if type(after) is not int or after<0 or not 1<=limit<=100:
            raise ValueError("invalid start cursor")
        with closing(self.connect_read()) as db,db:
            db.execute("BEGIN")
            floor,latest=db.execute("""SELECT floor,COALESCE((SELECT MAX(cursor) FROM receiver_log),floor)
                                       FROM receiver_state WHERE singleton=1""").fetchone()
            if after<floor:raise CursorExpired(floor)
            if after>latest:raise ValueError("cursor ahead")
            if after==latest:return [],latest
            rows=db.execute("SELECT cursor,event_id,frequency_hz FROM receiver_starts WHERE cursor>? ORDER BY cursor LIMIT ?",(after,limit)).fetchall()
            return rows,rows[-1][0] if len(rows)==limit else latest

    def channel_log(self, frequency_hz, limit=100):
        if type(frequency_hz) is not int or frequency_hz<=0 or type(limit) is not int or not 1<=limit<=1000:
            raise ValueError("invalid channel or limit")
        with closing(self.connect_read()) as db:
            return [decode(bytes(frame))[0] for frame, in db.execute("SELECT record FROM receiver_log WHERE frequency_hz=? ORDER BY cursor DESC LIMIT ?",(frequency_hz,limit))]

    def event_records(self,event_id,max_bytes=24*1024*1024,guard=None):
        if not isinstance(event_id,str) or not 1<=len(event_id)<=128:
            raise ValueError("invalid event id")
        with closing(self.connect_read()) as db:
            rows=[]
            used=0
            for frame, in db.execute("SELECT record FROM receiver_log WHERE event_id=? ORDER BY cursor",(event_id,)):
                if guard is not None and len(rows)%16==0:guard()
                used+=len(frame)
                if used>max_bytes:
                    raise ValueError("event exceeds read budget")
                rows.append(decode(bytes(frame)))
            return rows

    def recent_event_ids(self,frequency_hz=None,limit=100):
        if type(limit) is not int or not 1<=limit<=500:
            raise ValueError("invalid limit")
        if frequency_hz is not None and (type(frequency_hz) is not int or frequency_hz<=0):
            raise ValueError("invalid frequency")
        with closing(self.connect_read()) as db:
            return [r[0] for r in db.execute(
                "SELECT event_id FROM receiver_log WHERE (? IS NULL OR frequency_hz=?) GROUP BY event_id ORDER BY MAX(cursor) DESC LIMIT ?",
                (frequency_hz,frequency_hz,limit))]

    def channel_activity(self):
        with closing(self.connect_read()) as db:
            return {f:dict(last_cursor=c,received_utc=t,last_event=e)
                    for f,c,t,e in db.execute("SELECT frequency_hz,last_cursor,received_utc,last_event FROM channel_activity")}


class IngestWriter:
    """One ingest-owned writer; readers only see complete committed batches.

    No worker thread or unbounded queue. Archive may trail live audio by a
    bounded batch. Native page-reader waits are shortened to the remaining
    archive deadline; other input paths keep their previous flush policy.
    End-of-capture and acquisition faults always drain the accepted prefix.
    """
    MAX_RECORDS = 32
    MAX_BYTES = 128 * 1024
    MAX_DELAY = 0.020

    def __init__(self, owner):
        self.owner = owner
        self.db = None
        self.rows = []
        self.pending_bytes = 0
        self.since = 0.0
        self.failed = False
        self.telemetry = None

    def append(self, header, payload=b"", *, received_utc=None):
        if self.failed:
            raise OSError("receiver archive writer has failed")
        frequency, event_id = header["frequency_hz"], header["event_id"]
        if type(frequency) is not int or frequency <= 0 or not isinstance(event_id, str) or not event_id:
            raise ValueError("invalid channel or event")
        if "cursor" in header:
            raise ValueError("cursor is receiver assigned")
        # This is solely the bounded queue for AudioEvents (normally <=3200 B).
        payload = bytes(payload)
        if len(payload) > self.MAX_BYTES:
            raise ValueError("archive ingest payload exceeds batch budget")
        if self.pending_bytes + len(payload) > self.MAX_BYTES:
            self.flush()
        if not self.rows:
            self.since = monotonic()
        kind = header.get("type")
        activity = (kind in ("EVENT_START","EVENT_END","DATA")
                    and (kind != "DATA" or header.get("integrity_valid") is True))
        when = (received_utc or datetime.now(timezone.utc).isoformat()) if activity else None
        self.rows.append((dict(header), payload, frequency, event_id, when))
        self.pending_bytes += len(payload)
        if len(self.rows) >= self.MAX_RECORDS or self.pending_bytes >= self.MAX_BYTES:
            self.flush()

    def flush_if_due(self):
        if self.rows and monotonic() - self.since >= self.MAX_DELAY:
            self.flush()

    def wait_timeout_ms(self, maximum):
        """Ingest owner only: service a due batch before a blocking DMA poll.

        The live reader normally returns a page every ~2.7 ms. If it stalls,
        make the next poll end by the pending batch's 20 ms target, rather
        than waiting for another DMA page. Scheduling/transaction time is
        not a hard real-time guarantee.
        """
        if self.failed:
            raise OSError("receiver archive writer has failed")
        if not self.rows:
            return maximum
        remaining=self.MAX_DELAY-(monotonic()-self.since)
        if remaining<=0:
            self.flush()
            return maximum
        return min(maximum,max(1,int(remaining*1000)))

    def flush(self):
        if self.failed:
            raise OSError("receiver archive writer has failed")
        if not self.rows:
            return
        timed=self.telemetry
        started=monotonic_ns() if timed is not None else 0
        cpu_started=thread_time_ns() if timed is not None else 0
        committed=evicted=floor=used=0
        try:
            if self.db is None:
                self.db = self.owner.connect()
            db = self.db
            self.owner._storage_guard(db)
            with db:
                db.execute("BEGIN IMMEDIATE")
                last = db.execute("SELECT seq FROM sqlite_sequence WHERE name='receiver_log'").fetchone()
                cursor = last[0] if last else 0
                entries, starts, activity = [], [], []
                added = 0
                for header, payload, frequency, event_id, when in self.rows:
                    cursor += 1
                    frame = encode(dict(header,cursor=cursor),payload)
                    size = len(frame)
                    if size > self.owner.quota_bytes:
                        raise ValueError("record exceeds archive quota")
                    entries.append((cursor,frequency,event_id,frame,size))
                    added += size
                    if header.get("type") == "EVENT_START":
                        starts.append((cursor,event_id,frequency))
                    if when is not None:
                        activity.append((frequency,cursor,when,event_id))
                db.executemany("INSERT INTO receiver_log(cursor,frequency_hz,event_id,record,size) VALUES(?,?,?,?,?)",entries)
                if starts:
                    db.executemany("INSERT INTO receiver_starts VALUES (?,?,?)",starts)
                if activity:
                    db.executemany("INSERT INTO channel_activity VALUES (?,?,?,?) ON CONFLICT(frequency_hz) DO UPDATE SET last_cursor=excluded.last_cursor,received_utc=excluded.received_utc,last_event=excluded.last_event",activity)
                floor, used = db.execute("SELECT floor,used FROM receiver_state").fetchone()
                used += added
                if used > self.owner.quota_bytes:
                    for floor,size in db.execute("SELECT cursor,size FROM receiver_log ORDER BY cursor"):
                        used -= size
                        evicted += 1
                        if used <= self.owner.quota_bytes:
                            break
                    if used > self.owner.quota_bytes:
                        raise RuntimeError("archive accounting mismatch")
                    db.execute("DELETE FROM receiver_log WHERE cursor<=?",(floor,))
                    db.execute("DELETE FROM receiver_starts WHERE cursor<=?",(floor,))
                db.execute("UPDATE receiver_state SET floor=?,used=?",(floor,used))
            committed=len(self.rows)
            self.owner._publish_bounds(floor,cursor,used)
            self.rows.clear()
            self.pending_bytes = 0
            self.owner._storage_guard(db)
        except Exception:
            self.failed = True
            self.rows.clear()
            self.pending_bytes = 0
            raise
        finally:
            if timed is not None:
                timed(monotonic_ns()-started,committed,evicted if committed else 0,floor,used,thread_time_ns()-cpu_started)

    def clear_live(self, budget_ms=150):
        """Ingest owner only. A single atomic generation swap, no VACUUM.

        A small bounded busy timeout and progress deadline refuse a lengthy
        transaction instead of blocking the DMA consumer. SQLite commit/OS
        scheduling are not hard real-time; qualify on the physical receiver.
        Uncommitted batch rows are discarded only after a successful commit.
        """
        if self.failed:
            raise OSError("receiver archive writer has failed")
        if self.db is None:self.db=self.owner.connect()
        db=self.db;started=monotonic_ns();deadline=started+budget_ms*1000000
        timeout=db.execute("PRAGMA busy_timeout").fetchone()[0]
        checkpoint=db.execute("PRAGMA wal_autocheckpoint").fetchone()[0]
        archive_id=uuid.uuid4().hex
        try:
            db.execute("PRAGMA busy_timeout=25")
            db.execute("PRAGMA wal_autocheckpoint=0")
            db.set_progress_handler(lambda:int(monotonic_ns()>=deadline),256)
            db.execute("BEGIN IMMEDIATE")
            floor,used=db.execute("SELECT floor,used FROM receiver_state").fetchone()
            seq=db.execute("SELECT seq FROM sqlite_sequence WHERE name='receiver_log'").fetchone()
            count,latest=db.execute("SELECT COUNT(*),COALESCE(MAX(cursor),0) FROM receiver_log").fetchone()
            high=max(floor,latest,seq[0] if seq else 0)
            # Truncate optimization for whole-table DELETE; indexes emptied
            # with their table, never unlink the DB or force a checkpoint.
            db.execute("DELETE FROM receiver_log")
            db.execute("DELETE FROM receiver_starts")
            db.execute("DELETE FROM channel_activity")
            db.execute("UPDATE receiver_state SET floor=?,used=0 WHERE singleton=1",(high,))
            db.execute("UPDATE archive_identity SET archive_id=? WHERE singleton=1",(archive_id,))
            if monotonic_ns()>=deadline:raise TimeoutError("archive clear exceeded transaction budget")
            db.commit()
        except BaseException:
            db.set_progress_handler(None,0)
            if db.in_transaction:db.rollback()
            raise
        finally:
            db.set_progress_handler(None,0)
            db.execute("PRAGMA busy_timeout="+str(timeout))
            db.execute("PRAGMA wal_autocheckpoint="+str(checkpoint))
        pending=len(self.rows)
        self.rows.clear();self.pending_bytes=0
        self.owner.archive_id=archive_id
        self.owner._publish_bounds(high,high,0)
        return dict(state="cleared",archive_id=archive_id,floor=high,
                    cleared_records=count,discarded_pending=pending,
                    elapsed_ms=round((monotonic_ns()-started)/1e6,2))

    def close(self):
        try:
            if not self.failed:
                self.flush()
        finally:
            if self.db is not None:
                self.db.close()
                self.db = None
