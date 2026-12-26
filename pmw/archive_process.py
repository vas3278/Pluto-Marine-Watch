"""Private, bounded FIFO to the ingest-owned SQLite subprocess (Linux)."""
from collections import deque
from datetime import datetime, timezone
import marshal
import select
import signal
import socket
import struct
import subprocess
import sys
import time

from .receiver_log import ReceiverLog

SIZE = struct.Struct("!I")
ACK = struct.Struct("!cQ")
MAX_RECORD = 64 * 1024


class ArchiveProcess:
    # Thirty simultaneous one-second pre-roll bursts can enqueue >256
    # normal AUDIO records. Keep the 2 MiB bound independent of this count.
    MAX_RECORDS = 1024
    MAX_BYTES = 2 * 1024 * 1024
    TIMEOUT = 8.0
    STARTUP_TIMEOUT = 30.0

    def __init__(self, log, command=None):
        self.socket, child = socket.socketpair()
        self.socket.setblocking(False)
        self.sent = self.acked = self.queued_bytes = self.high_water = 0
        self.lengths = deque()
        self.unsent = deque()
        self.offset = 0
        self.incoming = bytearray()
        self.error = None
        self.done = False
        self.ready = False
        self.closed = False
        self.proc = None
        try:
            prefix = command or [sys.executable]
            self.proc = subprocess.Popen([*prefix, "-m", "pmw.archive_process", str(child.fileno()),
                    log.path, str(log.quota_bytes), str(log.physical_limit or 0), str(log.reserve_bytes)],
                    pass_fds=(child.fileno(),), stdin=subprocess.DEVNULL, start_new_session=True)
            child.close()
            self._wait(lambda: self.ready, self.STARTUP_TIMEOUT)
        except BaseException:
            self._dispose()
            raise
        finally:
            child.close()

    def _received(self):
        while True:
            try:
                reply = self.socket.recv(4096)
            except BlockingIOError:
                break
            if not reply:
                if not self.done:
                    raise OSError("archive subprocess stopped before commit acknowledgement")
                break
            self.incoming.extend(reply)
            while len(self.incoming) >= ACK.size:
                code, seq = ACK.unpack_from(self.incoming)
                del self.incoming[:ACK.size]
                if code == b"E":
                    raise OSError("archive subprocess reported a recording/storage failure")
                if code == b"R" and not self.ready and seq == 0:
                    self.ready = True
                    continue
                if code not in (b"A", b"D") or not self.acked <= seq <= self.sent:
                    raise OSError("invalid archive subprocess acknowledgement")
                while self.acked < seq:
                    self.queued_bytes -= self.lengths.popleft()
                    self.acked += 1
                if code == b"D":
                    if seq != self.sent:
                        raise OSError("archive subprocess closed with pending records")
                    self.done = True

    def _pump(self):
        self._received()
        while self.unsent:
            front = self.unsent[0]
            try:
                n = self.socket.send(memoryview(front)[self.offset:])
            except BlockingIOError:
                break
            if not n:
                raise OSError("archive subprocess socket made no progress")
            self.offset += n
            if self.offset == len(front):
                self.unsent.popleft()
                self.offset = 0

    def _wait(self, condition, timeout=None):
        until = time.monotonic() + (self.TIMEOUT if timeout is None else timeout)
        while not condition():
            self._pump()
            if condition():
                break
            remaining = until - time.monotonic()
            if remaining <= 0:
                raise OSError("archive subprocess timeout")
            select.select([self.socket], [self.socket] if self.unsent else [], [], remaining)

    def append(self, header, payload=b""):
        if self.error is not None:
            raise OSError(self.error)
        kind = header.get("type")
        activity = (kind in ("EVENT_START","EVENT_END","DATA")
                    and (kind != "DATA" or header.get("integrity_valid") is True))
        when = datetime.now(timezone.utc).isoformat() if activity else None
        encoded = marshal.dumps((header, bytes(payload), when), 4)
        size = SIZE.size + len(encoded)
        if size > MAX_RECORD:
            raise OSError("archive IPC record exceeds transfer limit")
        if len(self.lengths) >= self.MAX_RECORDS or self.queued_bytes + size > self.MAX_BYTES:
            self.flush()
            if len(self.lengths) >= self.MAX_RECORDS or self.queued_bytes + size > self.MAX_BYTES:
                self.error = "archive IPC backlog exhausted; acquisition stopped"
                raise OSError(self.error)
        self.unsent.append(SIZE.pack(len(encoded))+encoded)
        self.lengths.append(size)
        self.sent += 1
        self.queued_bytes += size
        self.high_water = max(self.high_water, self.queued_bytes)

    def flush_if_due(self):
        # The ingest loop pumps once per completed DMA page instead of making
        # two syscalls for every PCM callback. Child commits by time/size.
        if self.error is not None:
            raise OSError(self.error)

    def flush(self):
        if self.error is not None:
            raise OSError(self.error)
        try:
            self._pump()
        except OSError as exc:
            self.error = str(exc)
            raise

    def snapshot(self):
        return {"archive_backend":"process", "archive_pending_records":len(self.lengths),
                "archive_pending_bytes":self.queued_bytes,"archive_queue_high_water_bytes":self.high_water}

    def _dispose(self):
        self.socket.close()
        if self.proc is not None:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait()

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            # Even following a local queue-overflow rejection, drain prior
            # accepted records to their committed prefix when child is alive.
            self.unsent.append(SIZE.pack(0))
            self._wait(lambda: self.done)
            if self.proc.wait(timeout=self.TIMEOUT):
                raise OSError("archive subprocess exited unsuccessfully")
        except (OSError, subprocess.TimeoutExpired) as exc:
            self.error = self.error or str(exc)
            raise OSError(self.error) from exc
        finally:
            self._dispose()


def _child(fd, path, quota, physical, reserve):
    # Foreground Ctrl+C belongs to the receiver, which emits final GAP/END
    # records then sends ordered CLOSE and waits for durable commit.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    with socket.socket(fileno=fd) as peer:
        writer = None
        try:
            log = ReceiverLog(path, quota, physical or None, reserve)
            log._storage_guard()
            writer = log.ingest_writer()
            peer.sendall(ACK.pack(b"R", 0))
            received = acknowledged = 0
            pending = bytearray()
            while True:
                due = max(0, writer.MAX_DELAY-(time.monotonic()-writer.since)) if writer.rows else None
                ready, _, _ = select.select([peer], [], [], due)
                if ready:
                    block = peer.recv(MAX_RECORD)
                    if not block:
                        raise OSError("archive ingest ended without orderly close")
                    pending.extend(block)
                    end = 0
                    while len(pending)-end >= SIZE.size:
                        n = SIZE.unpack_from(pending, end)[0]
                        if n == 0:
                            if len(pending) != end+SIZE.size:
                                raise OSError("data after archive CLOSE")
                            writer.close()
                            peer.sendall(ACK.pack(b"D", received))
                            return 0
                        if n + SIZE.size > MAX_RECORD:
                            raise ValueError("invalid archive IPC length")
                        start = end+SIZE.size
                        if len(pending)-start < n:
                            break
                        header, payload, when = marshal.loads(pending[start:start+n])
                        writer.append(header, payload, received_utc=when)
                        received += 1
                        end = start+n
                    if end:
                        del pending[:end]
                writer.flush_if_due()
                committed = received-len(writer.rows)
                if committed > acknowledged:
                    peer.sendall(ACK.pack(b"A", committed))
                    acknowledged = committed
        except Exception as exc:
            print(f"PMW archive writer: {exc}", file=sys.stderr, flush=True)
            try:
                peer.sendall(ACK.pack(b"E", 0))
            except OSError:
                pass
            if writer is not None and writer.db is not None:
                writer.db.close()
            return 1


if __name__ == "__main__":
    fd, path, quota, physical, reserve = sys.argv[1:]
    raise SystemExit(_child(int(fd), path, int(quota), int(physical), int(reserve)))
