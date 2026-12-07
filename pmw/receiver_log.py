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
from contextlib import closing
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
        self.quota_bytes = quota_bytes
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
            self._evict(db)

    def connect(self):
        db=sqlite3.connect(self.path,timeout=5)
        if self.physical_limit is not None:
            page=db.execute("PRAGMA page_size").fetchone()[0]
            # Bound main database allocation; WAL remains a separate budget.
            db.execute("PRAGMA max_page_count="+str(self.physical_limit//page))
            db.execute("PRAGMA wal_autocheckpoint=64")
            db.execute("PRAGMA journal_size_limit=262144")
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

    def _storage_guard(self):
        if self.physical_limit is None and not self.reserve_bytes:return
        state=self.storage()
        if state["pressure"]:
            with closing(self.connect()) as db:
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
            self._evict(db)
            return cursor

    def bounds(self):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN")
            floor,used=db.execute("SELECT floor,used FROM receiver_state").fetchone()
            latest=db.execute("SELECT COALESCE(MAX(cursor),?) FROM receiver_log",(floor,)).fetchone()[0]
            return dict(floor=floor,latest=latest,used_bytes=used,quota_bytes=self.quota_bytes)

    def read(self, after=0, limit=100, max_bytes=2*1024*1024):
        if type(after) is not int or after<0 or type(limit) is not int or not 1<=limit<=1000:
            raise ValueError("invalid cursor or limit")
        if type(max_bytes) is not int or max_bytes<1:
            raise ValueError("invalid byte budget")
        with closing(self.connect()) as db, db:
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
        with closing(self.connect()) as db,db:
            db.execute("BEGIN")
            floor=db.execute("SELECT floor FROM receiver_state").fetchone()[0]
            if after<floor:raise CursorExpired(floor)
            latest=db.execute("SELECT COALESCE(MAX(cursor),?) FROM receiver_log",(floor,)).fetchone()[0]
            if after>latest:raise ValueError("cursor ahead")
            rows=db.execute("SELECT cursor,event_id,frequency_hz FROM receiver_starts WHERE cursor>? ORDER BY cursor LIMIT ?",(after,limit)).fetchall()
            return rows,rows[-1][0] if len(rows)==limit else latest

    def channel_log(self, frequency_hz, limit=100):
        if type(frequency_hz) is not int or frequency_hz<=0 or type(limit) is not int or not 1<=limit<=1000:
            raise ValueError("invalid channel or limit")
        with closing(self.connect()) as db:
            return [decode(bytes(frame))[0] for frame, in db.execute("SELECT record FROM receiver_log WHERE frequency_hz=? ORDER BY cursor DESC LIMIT ?",(frequency_hz,limit))]

    def event_records(self,event_id,max_bytes=24*1024*1024):
        if not isinstance(event_id,str) or not 1<=len(event_id)<=128:
            raise ValueError("invalid event id")
        with closing(self.connect()) as db:
            rows=[]
            used=0
            for frame, in db.execute("SELECT record FROM receiver_log WHERE event_id=? ORDER BY cursor",(event_id,)):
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
        with closing(self.connect()) as db:
            return [r[0] for r in db.execute(
                "SELECT event_id FROM receiver_log WHERE (? IS NULL OR frequency_hz=?) GROUP BY event_id ORDER BY MAX(cursor) DESC LIMIT ?",
                (frequency_hz,frequency_hz,limit))]

    def channel_activity(self):
        with closing(self.connect()) as db:
            return {f:dict(last_cursor=c,received_utc=t,last_event=e)
                    for f,c,t,e in db.execute("SELECT frequency_hz,last_cursor,received_utc,last_event FROM channel_activity")}
