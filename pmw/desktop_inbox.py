"""Portable durable machine-feed inbox. No ASR dependency in ingest path."""
import sqlite3
from contextlib import closing
from protocol.framing import encode, decode

class Inbox:
    def __init__(self,path):
        self.path=str(path)
        with closing(self.connect()) as db,db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS sources (source TEXT NOT NULL, archive TEXT NOT NULL, cursor INTEGER NOT NULL, PRIMARY KEY(source,archive))")
            db.execute("CREATE TABLE IF NOT EXISTS records (source TEXT NOT NULL, archive TEXT NOT NULL, cursor INTEGER NOT NULL, frame BLOB NOT NULL, PRIMARY KEY(source,archive,cursor))")
            db.execute("CREATE TABLE IF NOT EXISTS losses (source TEXT NOT NULL, archive TEXT NOT NULL, first_cursor INTEGER NOT NULL, last_cursor INTEGER NOT NULL, PRIMARY KEY(source,archive,first_cursor))")
    def connect(self):
        db=sqlite3.connect(self.path,timeout=10)
        db.execute("PRAGMA synchronous=FULL")
        return db
    def cursor(self,source,archive):
        with closing(self.connect()) as db:
            row=db.execute("SELECT cursor FROM sources WHERE source=? AND archive=?",(source,archive)).fetchone()
            return row[0] if row else 0
    def commit(self,source,archive,records):
        with closing(self.connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO sources VALUES (?,?,0)",(source,archive))
            cursor=db.execute("SELECT cursor FROM sources WHERE source=? AND archive=?",(source,archive)).fetchone()[0]
            for header,payload in records:
                seq=header.get("cursor")
                if type(seq) is not int or seq<=0:
                    raise ValueError("invalid cursor")
                frame=encode(header,payload)
                if seq<=cursor:
                    old=db.execute("SELECT frame FROM records WHERE source=? AND archive=? AND cursor=?",(source,archive,seq)).fetchone()
                    if old is None or decode(old[0])!=decode(frame):
                        raise ValueError("conflicting replay")
                    continue
                if seq!=cursor+1:
                    raise ValueError("unreported cursor gap")
                db.execute("INSERT INTO records VALUES (?,?,?,?)",(source,archive,seq,frame))
                cursor=seq
            db.execute("UPDATE sources SET cursor=? WHERE source=? AND archive=?",(cursor,source,archive))
            return cursor
    def mark_loss(self,source,archive,floor):
        if type(floor) is not int or floor<0:
            raise ValueError("invalid floor")
        with closing(self.connect()) as db,db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO sources VALUES (?,?,0)",(source,archive))
            cursor=db.execute("SELECT cursor FROM sources WHERE source=? AND archive=?",(source,archive)).fetchone()[0]
            if floor>cursor:
                db.execute("INSERT INTO losses VALUES (?,?,?,?)",(source,archive,cursor+1,floor))
                db.execute("UPDATE sources SET cursor=? WHERE source=? AND archive=?",(floor,source,archive))
            return max(cursor,floor)
    def read(self,source,archive,after=0,limit=100,max_bytes=2*1024*1024):
        if not 1<=limit<=1000 or max_bytes<1:
            raise ValueError("invalid read budget")
        with closing(self.connect()) as db:
            result=[]
            used=0
            for frame, in db.execute("SELECT frame FROM records WHERE source=? AND archive=? AND cursor>? ORDER BY cursor LIMIT ?",(source,archive,after,limit)):
                if result and used+len(frame)>max_bytes:
                    break
                result.append(decode(frame))
                used+=len(frame)
            return result
