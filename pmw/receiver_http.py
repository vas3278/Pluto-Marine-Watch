"""Read-only local receiver HTTP service. Host reference, not a radio driver."""
import argparse
import ipaddress
import hmac
import json
import os
import sys
import socket
import sqlite3
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler
from .http_admission import BoundedHTTPServer
from urllib.parse import urlsplit, parse_qs, unquote
from pathlib import Path
from .audio_archive import event_summaries, inspect_event, wav_bytes
from .receiver_log import ReceiverLog, CursorExpired
from protocol.framing import encode
from .local_archive import LocalArchive, ReceiverBusy
from .resource_monitor import ResourceMonitor
from .manual_navigation import ManualNavigation, fix as navigation_fix
from .plan_builder import STANDARD_CHANNELS, build, factory_request, route_kind
from .plan_preview import MAX_PREVIEW_BYTES, catalog, prepare

def handler(log, device_id="pluto", max_streams=4, tail_seconds=30, channel_plan=None, live=None,
            machine_only=False, status_provider=None, metric_provider=None, receiver_config=None,
            receiver_priority=False,squelch_provider=None,ais_provider=None,pressure_provider=None,manual_navigation=None,navigation_provider=None,internal_clear=None,continuous_live=False,processing_provider=None):
    config=receiver_config
    if config is None and channel_plan is None:
        config=build(factory_request(),allow_extended_tuning=True)
    channel_limit=config["hardware_channels"] if config and config["profile"]=="standard" else None
    preview_limit=channel_limit if channel_limit is not None else STANDARD_CHANNELS
    configured=tuple(config["routes"] if config is not None else channel_plan["channels"])
    plan_status=config["status"] if config is not None else channel_plan.get("status")
    voice_frequencies={c["frequency_hz"] for c in configured if route_kind(c["mode"])=="voice"}
    slots=threading.BoundedSemaphore(max_streams)
    monitor_lock=threading.Lock()
    monitor_stats=dict(connections=0,active=0,wire_bytes=0,writes=0,pauses=0,pause_reasons={})
    def route_enabled(f):
        return processing_provider is None or f not in processing_provider()["disabled_hz"]
    def archive_pressure():
        provider=pressure_provider or status_provider
        if not receiver_priority or not provider:
            return False
        state=provider()
        age=state.get("dma_reader_stats_age_ms")  # Optional for other status providers.
        return (state.get("radio")=="adapter_connected" and state.get("dma_reader_backend")=="native"
                and (state.get("dma_reader_queued",0)>=64 or (age is not None and age>=250)))
    def live_pressure_reason():
        provider=pressure_provider or status_provider
        if not receiver_priority or not provider:return None
        state=provider()
        if state.get("radio")!="adapter_connected" or state.get("dma_reader_backend")!="native":return None
        if state.get("dma_reader_queued",0)>=64:return "receiver_queue"
        age=state.get("dma_reader_stats_age_ms")
        if age is not None and age>=250:return "receiver_stats_stale"
        return None

    def check_archive_pressure():
        if archive_pressure():raise ReceiverBusy()
    workspace=LocalArchive(log,device_id,configured,metric_provider,archive_pressure)
    ui_slots=threading.BoundedSemaphore(2)
    resources=ResourceMonitor(log)
    manual=manual_navigation if manual_navigation is not None else ManualNavigation()
    def navigation():
        configured_fix=manual.snapshot()
        return navigation_fix(configured_fix["position"],configured_fix["source"],
                              navigation_provider() if navigation_provider else None)
    class Handler(BaseHTTPRequestHandler):
        @staticmethod
        def monitor_snapshot():
            with monitor_lock:
                return dict(monitor_stats,pause_reasons=dict(monitor_stats["pause_reasons"]))

        def selected_monitor(self,frequency,after,raw):
            """New opt-in current-head flow. Quiet PCM is kept only for the
            next opening; no quiet network/audio work, no reconnect on pressure.
            Legacy listeners keep the original wire contract."""
            quiet=deque(maxlen=16)
            active=False
            known=False
            paused=None
            last_send=0.0
            last_pcm_cursor=after
            generation=live.route_generation(frequency)
            def switched():
                return live.route_generation(frequency)!=generation or not route_enabled(frequency)
            def emit(records):
                nonlocal last_send
                data=b"".join(records)
                self.wfile.write(data);self.wfile.flush()
                last_send=time.monotonic()
                with monitor_lock:
                    monitor_stats["wire_bytes"]+=len(data);monitor_stats["writes"]+=1
            def state():
                return encode(dict(type="LIVE_STATE",cursor=after,active=active if known else None,paused=paused))
            def mark(reason,cursor):
                nonlocal active,paused,known
                quiet.clear();active=False;known=False
                if paused!=reason:
                    paused=reason
                    with monitor_lock:
                        monitor_stats["pauses"]+=1
                        counts=monitor_stats["pause_reasons"];counts[reason]=counts.get(reason,0)+1
                    emit([encode(dict(type="LIVE_PAUSE",cursor=cursor,reason=reason))])
            def frame(row):
                cursor,freq,pcm,opened,published=row
                age=max(0,time.monotonic_ns()//1000000-published)
                return encode(dict(type="LIVE_PCM",cursor=cursor,frequency_hz=freq,active=opened,
                                   sample_rate_hz=16000,published_ms=published,age_ms=age),pcm)
            # Ensure headers and one initial liveness marker arrive promptly.
            emit([state()])
            while True:
                if switched():
                    emit([encode(dict(type="LIVE_STATE",cursor=after,active=False,disabled=True))]);return
                reason=live_pressure_reason()
                if reason:
                    after=live.latest()
                    mark(reason,after)
                    if time.monotonic()-last_send>=.25:emit([state()])
                    time.sleep(.2)
                    continue
                floor,rows=live.read_selected(frequency,after,timeout=.1)
                if switched():
                    emit([encode(dict(type="LIVE_STATE",cursor=after,active=False,disabled=True))]);return
                # Recheck after a potentially slow wait, before any audio write.
                reason=live_pressure_reason()
                if reason:
                    after=live.latest();mark(reason,after);continue
                if after<floor:
                    after=live.latest();mark("live_ring_overrun",after);continue
                if paused is not None:
                    # Drop pre-pause samples and let new, current PCM arrive.
                    after=live.latest();paused=None;emit([state()]);continue
                pending=[]
                sent_cursor=last_pcm_cursor
                now=time.monotonic_ns()//1000000
                failed=False
                for row in rows:
                    after=row[0]
                    opened=row[3]
                    if now-row[4]>250:
                        quiet.clear()
                        if raw or opened or active:
                            after=live.latest();mark("stale_live_audio",after);failed=True;break
                        continue  # silence is not audible loss
                    known=True
                    if raw:
                        pending.append(frame(row));sent_cursor=row[0];active=opened
                    elif opened:
                        if not active:
                            # Exact last 80 ms, or the available fresh subset.
                            pending.extend(frame(q) for q in quiet if q[0]>sent_cursor and now-q[4]<=250)
                            quiet.clear()
                        pending.append(frame(row));sent_cursor=row[0];active=True
                    else:
                        if active:
                            # First closed block releases the browser's last
                            # pending voice block and starts its edge fade.
                            pending.append(frame(row));sent_cursor=row[0];active=False
                            quiet.clear()
                        quiet.append(row)
                        while len(quiet)>1 and sum(len(q[2]) for q in list(quiet)[1:])>=2560:
                            quiet.popleft()
                    if len(pending)>32:
                        after=live.latest();mark("live_ring_overrun",after);failed=True;break
                if failed:continue
                if pending and not switched():emit(pending);last_pcm_cursor=sent_cursor
                elif time.monotonic()-last_send>=.25:emit([state()])

        def setup(self):
            super().setup()
            self.connection.settimeout(5)
            if receiver_priority and sys.platform.startswith("linux"):
                # Linux PRIO_PROCESS for pid 0 is the calling thread, not
                # the DMA reader, service ingest, or the archive writer.
                try:
                    if os.getpriority(os.PRIO_PROCESS,0)<5:
                        os.setpriority(os.PRIO_PROCESS,0,5)
                except OSError:
                    pass  # The queue guard remains available without nice.

        def _admission_ready(self):
            ready=getattr(self.server,"request_ready",None)
            if ready is not None:
                ready(self.connection)

        def parse_request(self):
            result=super().parse_request()
            if result and self.command!="POST":
                self._admission_ready()
            return result

        def log_message(self,format,*args):
            if not getattr(self.server,"quiet_requests",False):
                super().log_message(format,*args)

        def reply(self, body, status=200, kind="application/json", headers=None):
            if isinstance(body,dict) or isinstance(body,list):
                body=json.dumps(body,ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type",kind)
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            for key,value in (headers or {}).items():
                self.send_header(key,str(value))
            self.end_headers()
            self.wfile.write(body)

        def expired(self, exc):
            return self.reply({"error":"cursor_expired","resume_after":exc.floor},410)

        def do_POST(self):
            self.close_connection=True
            if self.path=="/internal/archive-clear":
                if not machine_only or internal_clear is None or self.client_address[0]!="127.0.0.1":
                    return self.reply({"error":"not found"},404)
                token,boot,action=internal_clear
                supplied=self.headers.get_all("X-PMW-Internal") or []
                if (len(supplied)!=1 or not supplied[0].isascii() or not hmac.compare_digest(supplied[0],token)
                    or self.headers.get_all("X-PMW-Boot")!=[boot]
                    or self.headers.get_all("Content-Length")!=["0"] or self.headers.get("Transfer-Encoding")):
                    return self.reply({"error":"private archive control required"},403)
                self._admission_ready()
                r=action()
                return self.reply(r,200 if r.get("state")=="cleared" else 409)
            sql=self.path=="/api/v1/squelch" and squelch_provider is not None
            processing=self.path=="/api/v1/processing" and processing_provider is not None
            if machine_only or (not sql and not processing and self.path!="/api/v1/plans/validate"):
                return self.reply({"error":"not found"},404)
            if sql or processing:
                # Use the actual listener address, never client-controlled Host,
                # as the authority for this local state-changing endpoint. A
                # wildcard bind has no unambiguous authority and is read-only.
                ip,port=self.server.server_address[:2]
                allowed=set()
                try:
                    addr=ipaddress.ip_address(ip)
                    if not addr.is_unspecified:
                        literal=f"[{addr}]" if addr.version==6 else str(addr)
                        allowed.add(f"{literal}:{port}" if port!=80 else literal)
                        if addr.is_loopback:
                            allowed.add(f"localhost:{port}" if port!=80 else "localhost")
                except ValueError:
                    pass
                hosts=self.headers.get_all("Host") or []
                origins=self.headers.get_all("Origin") or []
                if (self.headers.get_all("X-PMW-Settings")!=["1"] or
                        len(hosts)!=1 or hosts[0] not in allowed or
                        origins!=["http://"+hosts[0]]):
                    return self.reply({"error":"local settings request required"},403)
            lengths=self.headers.get_all("Content-Length") or []
            if (self.headers.get("Transfer-Encoding") or len(lengths)!=1 or
                    not lengths[0].isascii() or not lengths[0].isdecimal() or len(lengths[0])>8):
                return self.reply({"error":"invalid request length"},400)
            length=int(lengths[0])
            if length>(256 if sql or processing else MAX_PREVIEW_BYTES):
                return self.reply({"error":"plan preview body too large"},413)
            if self.headers.get_content_type()!="application/json":
                return self.reply({"error":"use application/json"},415)
            if not ui_slots.acquire(blocking=False):
                return self.reply({"error":"workspace_busy"},503)
            try:
                try:
                    raw=self.rfile.read(length)
                    self._admission_ready()
                    if len(raw)!=length:raise ValueError("incomplete request")
                    value=json.loads(raw.decode("utf-8"))
                    if processing:return self.reply(processing_provider(value))
                    if sql:
                        if not isinstance(value,dict):
                            raise ValueError("invalid squelch settings")
                        return self.reply(squelch_provider(value))
                    return self.reply(prepare(value,standard_capacity=preview_limit))
                except (UnicodeError,json.JSONDecodeError,RecursionError):
                    return self.reply({"error":"invalid JSON"},400)
                except (ValueError,TypeError,KeyError) as exc:
                    return self.reply({"error":str(exc)},400)
                except (BrokenPipeError,ConnectionResetError,socket.timeout):
                    self.close_connection=True
            finally:
                ui_slots.release()

        def do_GET(self):
            url=urlsplit(self.path)
            query=parse_qs(url.query,keep_blank_values=True)
            try:
                if machine_only and url.path not in ("/api/v1/health","/api/v1/log","/api/v1/stream"):
                    return self.reply({"error":"machine endpoint only"},404)
                if url.path=="/api/v1/recording-clock":
                    from .recording_clock import clock_sample
                    from .time_sync import anchor_read
                    sample=clock_sample()
                    if sample is not None:
                        a=anchor_read(ref=sample)
                        if a is not None:sample["utc_anchor"]=a
                    return self.reply(sample or {})
                if url.path=="/api/v1/processing" and processing_provider is not None:
                    return self.reply(processing_provider())
                if url.path=="/api/v1/squelch" and squelch_provider is not None:
                    return self.reply(squelch_provider())
                if url.path=="/api/v1/plans/current":
                    running=status_provider() if status_provider else {}
                    profile=config["profile"] if config is not None else None
                    return self.reply(dict(profile=profile, plan_id=config["plan_id"] if config else None,
                        channel_limit=channel_limit,
                        configured_routes=list(configured),input_configured=receiver_config is not None,
                        input_state=running.get("radio","not_connected"), hardware_approved=False,
                        activation_ready=False))
                if url.path=="/api/v1/plans/catalog":
                    return self.reply(catalog(standard_capacity=preview_limit))
                if url.path in ("/","/classic"):
                    return self.reply(Path(__file__).with_name("index.html" if url.path=="/" else "receiver.html").read_bytes(),kind="text/html; charset=utf-8")
                if url.path in ("/auto_queue.js","/auto_listen.js","/channel_history.js","/plan_editor.js","/ais_targets.js","/live_listen.js","/audio_presentation.js","/recording_clock.js","/relative_map.js","/wmm2025.js"):
                    return self.reply(Path(__file__).with_name(url.path[1:]).read_bytes(),kind="application/javascript")
                if url.path=="/api/v1/simulation":
                    return self.reply({"simulated":False})
                if url.path=="/api/v1/navigation":
                    return self.reply(navigation())
                if url.path=="/api/v1/ais/targets":
                    return self.reply(ais_provider.targets() if ais_provider is not None else [])
                if url.path=="/api/v1/ais/raw":
                    return self.reply(ais_provider.raw_frames() if ais_provider is not None else [])
                if url.path=="/api/v1/radio/events":
                    return self.reply([])
                if url.path.startswith("/api/v1/desktop/"):
                    path=url.path[len("/api/v1/desktop/"):]
                    expensive=(path in ("events","history","auto/arrivals") or
                               path.startswith("auto/") and path.endswith("/pcm") or
                               path.startswith("events/") and path.endswith("/audio.wav"))
                    if expensive and archive_pressure():
                        raise ReceiverBusy()
                    if not ui_slots.acquire(blocking=False):
                        return self.reply({"error":"workspace_busy"},503)
                    try:
                        frequency=int(query["frequency_hz"][0]) if "frequency_hz" in query else None
                        if path=="channels":return self.reply(list(configured))
                        if path=="activity":return self.reply(workspace.activity())
                        if path=="health":
                            return self.reply(dict(archive=workspace.health(),feed=dict(state="local"),receiver=dict(status_provider() if status_provider else {},navigation_fix=navigation()),resources=resources.snapshot()))
                        if path=="auto/boundary":return self.reply(workspace.boundary())
                        if path=="auto/arrivals":return self.reply(workspace.arrivals(int(query.get("after",["0"])[0])))
                        if path=="events":return self.reply(workspace.list(frequency))
                        if path=="history":
                            if frequency is None:raise ValueError("frequency required")
                            item=workspace.history(frequency,query.get("anchor",[None])[0],query.get("direction",["latest"])[0])
                            return self.reply(item if item is not None else b"null")
                        if path.startswith("auto/") and path.endswith("/pcm"):
                            item=workspace.playback(unquote(path.split("/")[1]),int(query.get("after",["0"])[0]))
                            return self.reply(item if item is not None else {"error":"expired"},200 if item is not None else 404)
                        if path.startswith("events/") and path.endswith("/audio.wav"):
                            try:data=workspace.audio(unquote(path.split("/")[1]),presentation=query.get("presentation")==["1"])
                            except ValueError:return self.reply({"error":"recording unavailable"},409)
                            return self.reply(data,kind="audio/wav") if data is not None else self.reply({"error":"expired"},404)
                        return self.reply({"error":"not found"},404)
                    finally:
                        ui_slots.release()
                if url.path=="/api/v1/listen":
                    if live is None:
                        return self.reply({"error":"live source not connected"},503)
                    frequency=int(query.get("frequency_hz",["0"])[0])
                    if frequency and frequency not in voice_frequencies:
                        return self.reply({"error":"not a voice channel"},400)
                    if frequency and not route_enabled(frequency):return self.reply({"error":"route_disabled"},409)
                    realtime=query.get("realtime",["0"])==["1"]
                    if realtime and (not frequency or "after" in query):
                        return self.reply({"error":"realtime requires a selected voice and current head"},400)
                    monitor=query.get("monitor",[""])[0]
                    if monitor and (monitor not in ("sql","raw") or not realtime):
                        return self.reply({"error":"invalid monitor mode"},400)
                    if not continuous_live:monitor=""  # finite legacy host fixture
                    if not monitor and archive_pressure():return self.reply({"error":"receiver_busy"},503)
                    requested_after=int(query["after"][0]) if "after" in query else None
                    if not slots.acquire(blocking=False):
                        return self.reply({"error":"stream_capacity"},503)
                    subscribed=False
                    try:
                        try:
                            after=live.subscribe_selected(frequency) if realtime else live.subscribe(requested_after)
                            subscribed=True
                        except ValueError:
                            return self.reply({"error":"invalid live cursor"},409)
                        self.send_response(200)
                        self.send_header("Content-Type","application/x-pmw1")
                        self.send_header("Cache-Control","no-store")
                        self.send_header("Connection","close")
                        self.end_headers()
                        self.close_connection=True
                        if monitor:
                            with monitor_lock:
                                monitor_stats["connections"]+=1;monitor_stats["active"]+=1
                            try:self.selected_monitor(frequency,after,monitor=="raw")
                            finally:
                                with monitor_lock:monitor_stats["active"]-=1
                            return
                        deadline=None if realtime and continuous_live else time.monotonic()+tail_seconds
                        while deadline is None or time.monotonic()<deadline:
                            if frequency and not route_enabled(frequency):break
                            if archive_pressure():
                                self.wfile.write(encode(dict(type="GAP",cursor=after,reason="receiver_busy")));self.wfile.flush();break
                            floor,rows=live.read_selected(frequency,after,timeout=.1) if realtime else live.read(after)
                            pending=bytearray();stale=False
                            if after<floor:
                                pending.extend(encode(dict(type="GAP",cursor=floor,reason="live_ring_overrun")))
                                after=floor
                                if realtime:self.wfile.write(pending);self.wfile.flush();break
                            for row in rows:
                                cursor,freq,pcm,active=row[:4]
                                after=cursor
                                if (not frequency or frequency==freq) and freq in voice_frequencies and route_enabled(freq) and live.is_current(freq,cursor):
                                    h=dict(type="LIVE_PCM",cursor=cursor,frequency_hz=freq,active=active,sample_rate_hz=16000)
                                    if realtime:
                                        published=row[4];age=max(0,time.monotonic_ns()//1000000-published)
                                        if age>250:
                                            stale=True;pending.clear()
                                            pending.extend(encode(dict(type="GAP",cursor=cursor,reason="stale_live_audio")))
                                            break
                                        h.update(published_ms=published,age_ms=age)
                                    pending.extend(encode(h,pcm))
                                    if len(pending)>=65536:
                                        self.wfile.write(pending)
                                        pending.clear()
                            if stale:
                                self.wfile.write(pending);self.wfile.flush();break
                            pending.extend(encode(dict(type="LIVE_CURSOR",cursor=after)))
                            self.wfile.write(pending)
                            self.wfile.flush()
                    finally:
                        if subscribed:
                            if realtime:live.unsubscribe_selected(frequency)
                            else:live.unsubscribe()
                        slots.release()
                    return
                if url.path=="/api/v1/channels":
                    check_archive_pressure()
                    activity=log.channel_activity()
                    metrics=metric_provider() if metric_provider else {}
                    return self.reply({"device_id":device_id,"plan_status":plan_status,"channel_limit":channel_limit,"channels":[dict(ch,**activity.get(ch["frequency_hz"],dict(last_cursor=0,received_utc=None,last_event=None)),metrics=metrics.get(ch["frequency_hz"])) for ch in configured]})
                if url.path=="/api/v1/events":
                    check_archive_pressure()
                    frequency=int(query["frequency_hz"][0]) if "frequency_hz" in query else None
                    return self.reply(event_summaries(log,frequency,int(query.get("limit",["50"])[0]),guard=check_archive_pressure if receiver_priority else None))
                if url.path.startswith("/api/v1/events/") and url.path.endswith("/audio.wav"):
                    check_archive_pressure()
                    event_id=unquote(url.path[len("/api/v1/events/"):-len("/audio.wav")])
                    guard=check_archive_pressure if receiver_priority else None
                    records=log.event_records(event_id,guard=guard) if guard is not None else log.event_records(event_id)
                    summary,pcm=inspect_event(records,include_pcm=True,guard=guard)
                    check_archive_pressure()
                    if summary is None:
                        return self.reply({"error":"event not found"},404)
                    if pcm is None:
                        return self.reply({"error":"recording unavailable","status":summary["status"]},409)
                    return self.reply(wav_bytes(pcm),kind="audio/wav",headers={"X-PMW-Event-Status":summary["status"]})
                if url.path=="/api/v1/health":
                    bounds,age=log.cached_bounds()
                    return self.reply({"device_id":device_id,"archive_id":log.archive_id,"archive":bounds,
                        "archive_age_ms":age,"archive_stale":age>=2500,"mode":"local",
                        "navigation":"not_connected","ais":"not_connected",
                        **(ais_provider.health() if ais_provider is not None else {}),
                        **(status_provider() if status_provider else {"radio":"not_connected"}),
                        "navigation_fix":navigation()})
                if url.path=="/api/v1/channel-log":
                    check_archive_pressure()
                    return self.reply(log.channel_log(int(query["frequency_hz"][0]),int(query.get("limit",["100"])[0])))
                if url.path not in ("/api/v1/log","/api/v1/stream"):
                    return self.reply({"error":"not found"},404)
                check_archive_pressure()
                generation=log.archive_id
                if "archive_id" in query and query["archive_id"][0]!=generation:
                    return self.reply({"error":"archive_changed"},409)
                after=int(query.get("after",["0"])[0])
                limit=int(query.get("limit",["100"])[0])
                if after>log.bounds()["latest"]:
                    return self.reply({"error":"cursor_ahead"},409)
                rows=log.read(after,limit)
                check_archive_pressure()
                if generation!=log.archive_id:return self.reply({"error":"archive_changed"},409)
                if url.path=="/api/v1/log":
                    return self.reply(b"".join(frame for _,frame in rows),kind="application/x-pmw1",
                        headers={"X-PMW-Next-Cursor":rows[-1][0] if rows else after,"X-PMW-Archive-ID":generation})
                if not slots.acquire(blocking=False):
                    return self.reply({"error":"stream_capacity"},503)
                try:
                    self.send_response(200)
                    self.send_header("Content-Type","application/x-pmw1")
                    self.send_header("X-PMW-Archive-ID",generation)
                    self.send_header("Cache-Control","no-store")
                    self.send_header("Connection","close")
                    self.end_headers()
                    self.close_connection=True
                    deadline=time.monotonic()+tail_seconds
                    while time.monotonic()<deadline:
                        if archive_pressure() or generation!=log.archive_id:break
                        for j,(cursor,frame) in enumerate(rows):
                            if j%16==0 and (archive_pressure() or generation!=log.archive_id):return
                            self.wfile.write(frame)
                            after=cursor
                        self.wfile.flush()
                        if not rows:
                            time.sleep(0.1)
                        if archive_pressure() or generation!=log.archive_id:break
                        try:
                            rows=log.read(after,limit)
                        except CursorExpired:
                            # HTTP status cannot change after streaming starts.
                            # Reconnect with last durable cursor yields explicit 410.
                            break
                        except sqlite3.OperationalError as exc:
                            if getattr(exc,"sqlite_errorcode",0)&255 not in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED):raise
                            # Already sent stream headers, so close cleanly; reconnect.
                            break
                finally:
                    slots.release()
            except ReceiverBusy:
                return self.reply({"error":"receiver_busy"},503,headers={"Retry-After":"1"})
            except sqlite3.OperationalError as exc:
                if getattr(exc,"sqlite_errorcode",0)&255 not in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED):raise
                return self.reply({"error":"archive_busy"},503,headers={"Retry-After":"1"})
            except CursorExpired as exc:
                return self.expired(exc)
            except (ValueError,KeyError,IndexError):
                return self.reply({"error":"invalid request"},400)
            except (BrokenPipeError,ConnectionResetError,socket.timeout):
                self.close_connection=True
    return Handler

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--db",required=True)
    parser.add_argument("--quota-bytes",type=int,required=True)
    parser.add_argument("--physical-limit",type=int)
    parser.add_argument("--reserve-bytes",type=int,default=0)
    parser.add_argument("--port",type=int,default=8090)
    parser.add_argument("--device-id",default="pluto")
    parser.add_argument("--machine-port",type=int,default=8091)
    args=parser.parse_args()
    log=ReceiverLog(args.db,args.quota_bytes,args.physical_limit,args.reserve_bytes)
    monitor_stop=threading.Event()
    log.start_bounds_monitor(monitor_stop)
    with BoundedHTTPServer(("127.0.0.1",args.port),handler(log,args.device_id)) as server, \
         BoundedHTTPServer(("127.0.0.1",args.machine_port),handler(log,args.device_id,machine_only=True),max_workers=4) as machine:
        worker=threading.Thread(target=machine.serve_forever,daemon=True)
        worker.start()
        try:
            server.serve_forever()
        finally:
            monitor_stop.set()
            machine.shutdown()
            worker.join()

if __name__=="__main__":
    main()
