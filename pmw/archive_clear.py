"""Stopped-only operator clear of the fixed, dedicated RAM receiver archive.

No path input from HTTP; no unlink, VACUUM, RF action or change to IQ/calibration
state. Hold the receiver's actual wrapper flock through the SQL transaction.
"""
import fcntl
import os
from pathlib import Path
import sqlite3
import stat
import uuid
from contextlib import closing

ARCHIVE=Path("/mnt/pmw-bench/ring.sqlite")
CONTROL_LOCK=Path("/run/pmw-bench/receiver.lock")
TABLES={"receiver_log","receiver_starts","receiver_index_state","receiver_state",
        "archive_identity","channel_activity","sqlite_sequence"}

def _private_directory(path):
    s=path.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.geteuid() or s.st_mode&0o077:
        raise OSError("unsafe archive/controller directory")

def _fixed_ram_mount(path):
    _private_directory(path)
    if path.resolve(strict=True)!=path or path.stat().st_dev==Path("/").stat().st_dev:
        raise OSError("archive storage is not a dedicated RAM filesystem")
    matches=[]
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        left,right=line.split(" - ",1)
        fields=left.split()
        if fields[4]==str(path):matches.append((right.split()[0],fields[5].split(",")))
    if len(matches)!=1 or matches[0][0]!="tmpfs" or "rw" not in matches[0][1]:
        raise OSError("archive mount is not a single writable dedicated tmpfs")

def _safe_file(path,missing=False):
    try:s=path.lstat()
    except FileNotFoundError:
        if missing:return False
        raise
    if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.geteuid() or s.st_nlink!=1:
        raise OSError("unsafe archive/controller file")
    return True

def _clear_db(path):
    # The private directory and wrapper flock prevent legitimate path changes.
    # Refuse symlinks/hardlinks for all SQLite-owned names; never unlink them.
    present=_safe_file(path,missing=True)
    for suffix in ("-wal","-shm","-journal"):
        if _safe_file(Path(str(path)+suffix),missing=True) and not present:
            raise OSError("orphaned archive sidecar")
    if not present:return dict(already_empty=True,cleared_records=0,floor=None,archive_id=None,checkpoint=True)
    with closing(sqlite3.connect(path.as_uri()+"?mode=rw",uri=True,timeout=.25,isolation_level=None)) as db:
        # EXCLUSIVE locking mode in WAL refuses any independent DB connection
        # that still owns a read/write transaction, not just another writer.
        if db.execute("PRAGMA journal_mode").fetchone()[0]!="wal":raise OSError("unexpected archive journal mode")
        if db.execute("PRAGMA locking_mode=EXCLUSIVE").fetchone()[0]!="exclusive":raise OSError("exclusive archive lock unavailable")
        db.execute("BEGIN EXCLUSIVE")
        try:
            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if tables!=TABLES or db.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view') LIMIT 1").fetchone():
                raise OSError("unexpected archive schema")
            state=db.execute("SELECT singleton,floor,used FROM receiver_state").fetchall()
            ident=db.execute("SELECT singleton,archive_id FROM archive_identity").fetchall()
            seq=db.execute("SELECT seq FROM sqlite_sequence WHERE name='receiver_log'").fetchall()
            if (len(state)!=1 or state[0][0]!=1 or len(ident)!=1 or ident[0][0]!=1
                    or not isinstance(ident[0][1],str) or not ident[0][1] or len(seq)>1):
                raise OSError("invalid archive metadata")
            floor,used=state[0][1:];last=seq[0][0] if seq else 0
            count,latest,computed,first,min_size=db.execute("SELECT COUNT(*),COALESCE(MAX(cursor),0),COALESCE(SUM(size),0),COALESCE(MIN(cursor),0),COALESCE(MIN(size),0) FROM receiver_log").fetchone()
            if (any(type(v) is not int or v<0 for v in (floor,used,last,count,latest,computed))
                    or used!=computed or last<max(floor,latest) or (count and (first<=floor or min_size<=0))):
                raise OSError("archive accounting/cursor integrity unavailable")
            # Preserve AUTOINCREMENT sequence across clear. Old numeric cursors
            # never alias new records; an old high-water cursor can continue,
            # older cursors report loss and archive-aware clients see new id.
            high=max(last,floor,latest);archive_id=uuid.uuid4().hex
            db.execute("DELETE FROM receiver_log")
            db.execute("DELETE FROM receiver_starts")
            db.execute("DELETE FROM channel_activity")
            db.execute("UPDATE receiver_state SET floor=?,used=0 WHERE singleton=1",(high,))
            db.execute("UPDATE archive_identity SET archive_id=? WHERE singleton=1",(archive_id,))
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:db.execute("ROLLBACK")
            raise
        # Logical clear is committed. Checkpoint is an optimization, not a
        # reason to misreport a successful clear as failure; retain DB capacity.
        try:checkpoint=db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]==0
        except sqlite3.Error:checkpoint=False
        return dict(already_empty=False,cleared_records=count,floor=high,archive_id=archive_id,checkpoint=checkpoint)

def _clear_with_lock(path,lock,verify_mount):
    _private_directory(lock.parent)
    _safe_file(lock)
    fd=os.open(lock,os.O_RDWR|os.O_NOFOLLOW|os.O_CLOEXEC)
    try:
        s=os.fstat(fd);t=lock.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.geteuid() or s.st_nlink!=1 or (s.st_dev,s.st_ino)!=(t.st_dev,t.st_ino):
            raise OSError("unsafe controller lock")
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise OSError("receiver controller lock busy; stop receiver first")
        verify_mount(path.parent)
        return _clear_db(path)
    except sqlite3.Error as e:raise OSError("archive busy or invalid; clear refused") from e
    finally:os.close(fd)

def clear_stopped_archive():
    return _clear_with_lock(ARCHIVE,CONTROL_LOCK,_fixed_ram_mount)
