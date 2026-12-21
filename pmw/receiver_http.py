"""Read-only local receiver HTTP service. Host reference, not a radio driver."""
import argparse
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs, unquote
from pathlib import Path
from .audio_archive import event_summaries, inspect_event, wav_bytes
from .receiver_log import ReceiverLog, CursorExpired
from protocol.framing import encode
from .local_archive import LocalArchive
from .resource_monitor import ResourceMonitor
from .plan_builder import STANDARD_CHANNELS, build, factory_request, route_kind
from .plan_preview import MAX_PREVIEW_BYTES, catalog, prepare

def handler(log, device_id="pluto", max_streams=4, tail_seconds=30, channel_plan=None, live=None,
            machine_only=False, status_provider=None, metric_provider=None, receiver_config=None):
    config=receiver_config
    if config is None and channel_plan is None:
        config=build(factory_request(),allow_extended_tuning=True)
    channel_limit=config["hardware_channels"] if config and config["profile"]=="standard" else None
    preview_limit=channel_limit if channel_limit is not None else STANDARD_CHANNELS
    configured=tuple(config["routes"] if config is not None else channel_plan["channels"])
    plan_status=config["status"] if config is not None else channel_plan.get("status")
    voice_frequencies={c["frequency_hz"] for c in configured if route_kind(c["mode"])=="voice"}
    slots=threading.BoundedSemaphore(max_streams)
    workspace=LocalArchive(log,device_id,configured,metric_provider)
    ui_slots=threading.BoundedSemaphore(2)
    resources=ResourceMonitor(log)
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)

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
            if machine_only or self.path!="/api/v1/plans/validate":
                return self.reply({"error":"not found"},404)
            lengths=self.headers.get_all("Content-Length") or []
            if (self.headers.get("Transfer-Encoding") or len(lengths)!=1 or
                    not lengths[0].isascii() or not lengths[0].isdecimal() or len(lengths[0])>8):
                return self.reply({"error":"invalid request length"},400)
            length=int(lengths[0])
            if length>MAX_PREVIEW_BYTES:
                return self.reply({"error":"plan preview body too large"},413)
            if self.headers.get_content_type()!="application/json":
                return self.reply({"error":"use application/json"},415)
            if not ui_slots.acquire(blocking=False):
                return self.reply({"error":"workspace_busy"},503)
            try:
                try:
                    raw=self.rfile.read(length)
                    if len(raw)!=length:raise ValueError("incomplete request")
                    return self.reply(prepare(json.loads(raw.decode("utf-8")),standard_capacity=preview_limit))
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
                if url.path in ("/auto_queue.js","/auto_listen.js","/channel_history.js","/plan_editor.js"):
                    return self.reply(Path(__file__).with_name(url.path[1:]).read_bytes(),kind="application/javascript")
                if url.path=="/api/v1/simulation":
                    return self.reply({"simulated":False})
                if url.path=="/api/v1/navigation":
                    return self.reply({"valid":False})
                if url.path in ("/api/v1/ais/targets","/api/v1/radio/events"):
                    return self.reply([])
                if url.path.startswith("/api/v1/desktop/"):
                    if not ui_slots.acquire(blocking=False):
                        return self.reply({"error":"workspace_busy"},503)
                    try:
                        path=url.path[len("/api/v1/desktop/"):]
                        frequency=int(query["frequency_hz"][0]) if "frequency_hz" in query else None
                        if path=="channels":return self.reply(list(configured))
                        if path=="activity":return self.reply(workspace.activity())
                        if path=="health":
                            return self.reply(dict(archive=workspace.health(),feed=dict(state="local"),receiver=status_provider() if status_provider else {},resources=resources.snapshot()))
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
                            try:data=workspace.audio(unquote(path.split("/")[1]))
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
                    after=int(query.get("after",[str(live.latest())])[0])
                    if after<0 or after>live.latest():
                        return self.reply({"error":"invalid live cursor"},409)
                    if not slots.acquire(blocking=False):
                        return self.reply({"error":"stream_capacity"},503)
                    try:
                        self.send_response(200)
                        self.send_header("Content-Type","application/x-pmw1")
                        self.send_header("Cache-Control","no-store")
                        self.send_header("Connection","close")
                        self.end_headers()
                        self.close_connection=True
                        deadline=time.monotonic()+tail_seconds
                        while time.monotonic()<deadline:
                            floor,rows=live.read(after)
                            if after<floor:
                                self.wfile.write(encode(dict(type="GAP",cursor=floor)))
                                after=floor
                            for cursor,freq,pcm,active in rows:
                                after=cursor
                                if (not frequency or frequency==freq) and freq in voice_frequencies:
                                    self.wfile.write(encode(dict(type="LIVE_PCM",cursor=cursor,frequency_hz=freq,active=active,sample_rate_hz=16000),pcm))
                            self.wfile.write(encode(dict(type="LIVE_CURSOR",cursor=after)))
                            self.wfile.flush()
                    finally:
                        slots.release()
                    return
                if url.path=="/api/v1/channels":
                    activity=log.channel_activity()
                    metrics=metric_provider() if metric_provider else {}
                    return self.reply({"device_id":device_id,"plan_status":plan_status,"channel_limit":channel_limit,"channels":[dict(ch,**activity.get(ch["frequency_hz"],dict(last_cursor=0,received_utc=None,last_event=None)),metrics=metrics.get(ch["frequency_hz"])) for ch in configured]})
                if url.path=="/api/v1/events":
                    frequency=int(query["frequency_hz"][0]) if "frequency_hz" in query else None
                    return self.reply(event_summaries(log,frequency,int(query.get("limit",["50"])[0])))
                if url.path.startswith("/api/v1/events/") and url.path.endswith("/audio.wav"):
                    event_id=unquote(url.path[len("/api/v1/events/"):-len("/audio.wav")])
                    summary,pcm=inspect_event(log.event_records(event_id),include_pcm=True)
                    if summary is None:
                        return self.reply({"error":"event not found"},404)
                    if pcm is None:
                        return self.reply({"error":"recording unavailable","status":summary["status"]},409)
                    return self.reply(wav_bytes(pcm),kind="audio/wav",headers={"X-PMW-Event-Status":summary["status"]})
                if url.path=="/api/v1/health":
                    return self.reply({"device_id":device_id,"archive_id":log.archive_id,"archive":log.bounds(),"mode":"local","navigation":"not_connected","ais":"not_connected",**(status_provider() if status_provider else {"radio":"not_connected"})})
                if url.path=="/api/v1/channel-log":
                    return self.reply(log.channel_log(int(query["frequency_hz"][0]),int(query.get("limit",["100"])[0])))
                if url.path not in ("/api/v1/log","/api/v1/stream"):
                    return self.reply({"error":"not found"},404)
                if "archive_id" in query and query["archive_id"][0]!=log.archive_id:
                    return self.reply({"error":"archive_changed"},409)
                after=int(query.get("after",["0"])[0])
                limit=int(query.get("limit",["100"])[0])
                if after>log.bounds()["latest"]:
                    return self.reply({"error":"cursor_ahead"},409)
                rows=log.read(after,limit)
                if url.path=="/api/v1/log":
                    return self.reply(b"".join(frame for _,frame in rows),kind="application/x-pmw1",
                        headers={"X-PMW-Next-Cursor":rows[-1][0] if rows else after,"X-PMW-Archive-ID":log.archive_id})
                if not slots.acquire(blocking=False):
                    return self.reply({"error":"stream_capacity"},503)
                try:
                    self.send_response(200)
                    self.send_header("Content-Type","application/x-pmw1")
                    self.send_header("X-PMW-Archive-ID",log.archive_id)
                    self.send_header("Cache-Control","no-store")
                    self.send_header("Connection","close")
                    self.end_headers()
                    self.close_connection=True
                    deadline=time.monotonic()+tail_seconds
                    while time.monotonic()<deadline:
                        for cursor,frame in rows:
                            self.wfile.write(frame)
                            after=cursor
                        self.wfile.flush()
                        if not rows:
                            time.sleep(0.1)
                        try:
                            rows=log.read(after,limit)
                        except CursorExpired:
                            # HTTP status cannot change after streaming starts.
                            # Reconnect with last durable cursor yields explicit 410.
                            break
                finally:
                    slots.release()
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
    with ThreadingHTTPServer(("127.0.0.1",args.port),handler(log,args.device_id)) as server, \
         ThreadingHTTPServer(("127.0.0.1",args.machine_port),handler(log,args.device_id,machine_only=True)) as machine:
        worker=threading.Thread(target=machine.serve_forever,daemon=True)
        worker.start()
        try:
            server.serve_forever()
        finally:
            machine.shutdown()
            worker.join()

if __name__=="__main__":
    main()
