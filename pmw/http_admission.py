"""Bound the PMW accept/worker path independently of application routes."""
from http.server import ThreadingHTTPServer
import socket
import sys
import threading
import time

_BODY=b'{"error":"server_busy"}'
_BUSY=(b"HTTP/1.0 503 Service Unavailable\r\n"
       b"Connection: close\r\nCache-Control: no-store\r\nRetry-After: 1\r\n"
       b"Content-Type: application/json\r\nContent-Length: "+
       str(len(_BODY)).encode("ascii")+b"\r\n\r\n"+_BODY)


class BoundedHTTPServer(ThreadingHTTPServer):
    # Buffer short local bursts while bounding active header/body readers.
    # A saturated application should shed load, not spawn more workers.
    request_queue_size=32

    def __init__(self,address,handler,*,max_workers=8,prelude_timeout=5.0,quiet_requests=False):
        if not 1<=max_workers<=64:
            raise ValueError("invalid HTTP worker limit")
        if prelude_timeout<=0:
            raise ValueError("invalid HTTP prelude timeout")
        self._workers=threading.BoundedSemaphore(max_workers)
        self._prelude_timeout=prelude_timeout
        self.quiet_requests=quiet_requests
        self._admission_lock=threading.Lock()
        self._prelude={}
        self._active=self._rejected=self._expired=self._errors=0
        self._last_error=None
        super().__init__(address,handler)

    def request_ready(self,request):
        """End the hard prelude deadline after headers and any bounded body."""
        with self._admission_lock:
            self._prelude.pop(request,None)

    def diagnostics(self):
        with self._admission_lock:
            return dict(active_workers=self._active,admission_rejected=self._rejected,
                        prelude_timeouts=self._expired,handler_errors=self._errors,
                        last_handler_error=self._last_error)

    def handle_error(self,request,address):
        if not self.quiet_requests:
            return super().handle_error(request,address)
        # Production bench diagnostics stay in RAM, never in the foreground
        # SSH/ACM stderr writer which can block both listeners.
        with self._admission_lock:
            self._errors+=1
            self._last_error=sys.exc_info()[0].__name__

    def service_actions(self):
        # Runs in the listener thread. A drip-fed HTTP line/body must not
        # occupy an admission slot forever by resetting socket idle timeout.
        now=time.monotonic()
        with self._admission_lock:
            expired=[sock for sock,till in self._prelude.items() if till<=now]
            for sock in expired:
                del self._prelude[sock]
            self._expired+=len(expired)
        for sock in expired:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        super().service_actions()

    def process_request(self,request,address):
        if not self._workers.acquire(blocking=False):
            with self._admission_lock:
                self._rejected+=1
            # Reject without blocking the accept loop or starting a worker.
            # A socket already gone or without send buffer is simply closed.
            try:
                request.setblocking(False)
                try:
                    request.recv(4096)  # discard a queued request if present
                except BlockingIOError:
                    pass
                request.send(_BUSY)     # best effort, never retry a partial send
            except OSError:
                pass
            finally:
                self.shutdown_request(request)
            return
        with self._admission_lock:
            self._active+=1
            self._prelude[request]=time.monotonic()+self._prelude_timeout
        try:
            super().process_request(request,address)
        except BaseException:
            self._release_worker(request)
            raise

    def _release_worker(self,request):
        with self._admission_lock:
            self._prelude.pop(request,None)
            self._active-=1
        self._workers.release()

    def process_request_thread(self,request,address):
        try:
            super().process_request_thread(request,address)
        finally:
            self._release_worker(request)
