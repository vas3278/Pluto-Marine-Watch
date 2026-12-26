"""Local-only scaffold; no hardware or external network connections."""
import argparse, json, sqlite3, uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from contextlib import closing

def now(): return datetime.now(timezone.utc).isoformat()

class Store:
    def __init__(self, path):
        self.path = path
        with closing(self.connect()) as db, db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, time TEXT NOT NULL, channel INTEGER NOT NULL, frequency_hz INTEGER NOT NULL, sender TEXT, recipient TEXT, text TEXT NOT NULL, status TEXT NOT NULL, simulated INTEGER NOT NULL)')
    def connect(self):
        db=sqlite3.connect(self.path, timeout=10); db.row_factory=sqlite3.Row; return db
    def seed(self):
        with closing(self.connect()) as db, db:
            if db.execute('SELECT COUNT(*) FROM events').fetchone()[0]: return
            db.execute('INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?)',(str(uuid.uuid4()),now(),16,156800000,'DEMO ALPHA','DEMO BRAVO','This is a synthetic test message.','new',1))
    def events(self, channel=None, query=''):
        with closing(self.connect()) as db:
            return [dict(r) for r in db.execute('SELECT * FROM events WHERE (? IS NULL OR channel=?) AND (text LIKE ? OR sender LIKE ? OR recipient LIKE ?) ORDER BY time DESC LIMIT 500',(channel,channel,*(['%'+query+'%']*3)))]
    def status(self, id, status):
        if status not in ('new','reviewed','requires_reply','handled'): raise ValueError('Invalid status')
        with closing(self.connect()) as db, db:
            return db.execute('UPDATE events SET status=? WHERE id=?',(status,id)).rowcount==1

def handler(store, simulator=None, receiver=None, archive=None, feed_status=None):
    class Handler(BaseHTTPRequestHandler):
        def send(self, data, status=200, kind='application/json'):
            body=json.dumps(data,ensure_ascii=False).encode() if kind=='application/json' else data if isinstance(data,bytes) else data.encode()
            self.send_response(status); self.send_header('Content-Type',kind if kind=='audio/wav' else kind+'; charset=utf-8'); self.send_header('Content-Length',str(len(body))); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            p=urlsplit(self.path); q=parse_qs(p.query)
            if p.path=='/': return self.send(Path(__file__).with_name('index.html').read_text(encoding='utf-8'),kind='text/html')
            if p.path in ('/auto_queue.js','/auto_listen.js','/channel_history.js','/audio_presentation.js','/live_listen.js','/recording_clock.js','/ais_targets.js','/relative_map.js','/wmm2025.js'): return self.send(Path(__file__).with_name(p.path[1:]).read_text(encoding='utf-8'),kind='application/javascript')
            if p.path=='/api/v1/recording-clock': return self.send({}) # remote archive cannot anchor its receiver boot
            if p.path=='/api/v1/health':
                fix=receiver.navigation_fix() if receiver else None
                return self.send({'version':'0.0.5','mode':'simulation' if simulator else ('network' if receiver else 'offline'),'radio':'not_connected','navigation':'simulated' if simulator else (fix['connection'] if fix else 'not_connected'),'navigation_fix':fix,'ais':'simulated' if simulator else 'not_connected','asr':'not_connected'})
            if p.path=='/api/v1/desktop/health':
                return self.send(dict(archive=archive.health() if archive else None,feed=feed_status() if feed_status else {"state":"not_configured"}))
            if p.path=='/api/v1/desktop/auto/boundary':
                return self.send(archive.boundary() if archive else [])
            if p.path=='/api/v1/desktop/auto/arrivals':
                try:
                    return self.send(archive.arrivals(int(q.get("after",["0"])[0])) if archive else [])
                except ValueError:
                    return self.send({"error":"invalid cursor"},400)
            if p.path=='/api/v1/desktop/history':
                try:
                    frequency=int(q["frequency_hz"][0])
                    direction=q.get("direction",["latest"])[0]
                    anchor=q.get("anchor",[None])[0]
                    return self.send(archive.history(frequency,anchor,direction) if archive else None)
                except (ValueError,KeyError,IndexError):
                    return self.send({"error":"invalid history query"},400)
            if p.path=='/api/v1/desktop/activity':
                return self.send(archive.activity() if archive else [])
            if p.path=='/api/v1/desktop/channels':
                plan=json.loads((Path(__file__).resolve().parents[1]/"config/marine_channels_candidate.json").read_text(encoding="utf-8"))
                # This is a desktop frequency catalogue, not any receiver's active plan.
                channels=plan["channels"]
                known={r["frequency_hz"] for r in channels}
                if archive:
                    recorded=dict(archive.recorded_frequencies())
                    channels=[dict(row,has_voice=True) if recorded.get(row["frequency_hz"]) else row
                              for row in channels]
                    channels.extend(dict(frequency_hz=f,channel=None,mode="ARCHIVE",
                                         archive_only=True,has_voice=voice)
                                    for f,voice in recorded.items() if f not in known)
                return self.send(channels)
            if p.path.startswith('/api/v1/desktop/auto/') and p.path.endswith('/pcm'):
                ident=p.path.split('/')[-2]
                try:
                    data=archive.playback(ident,int(q.get("after",["0"])[0])) if archive else None
                    return self.send(data) if data is not None else self.send({"error":"not found"},404)
                except ValueError:
                    return self.send({"error":"invalid playback"},400)
            if p.path=='/api/v1/desktop/events':
                try:
                    return self.send(archive.list(int(q["frequency_hz"][0]) if "frequency_hz" in q else None) if archive else [])
                except ValueError:
                    return self.send({"error":"invalid event query"},400)
            if p.path.startswith('/api/v1/desktop/events/') and p.path.endswith('/audio.wav'):
                ident=p.path.split('/')[-2]
                if not archive or len(ident)!=64 or any(c not in '0123456789abcdef' for c in ident):
                    return self.send({"error":"not found"},404)
                try:
                    data=archive.audio(ident,presentation=q.get('presentation')==['1'])
                except ValueError:
                    return self.send({"error":"event not playable"},409)
                return self.send(data,kind="audio/wav") if data is not None else self.send({"error":"not found"},404)
            if p.path=='/api/v1/simulation': return self.send(simulator.snapshot() if simulator else {'simulated':False})
            if p.path=='/api/v1/navigation' and receiver: return self.send(receiver.snapshot())
            if p.path=='/api/v1/navigation' and simulator: return self.send(simulator.snapshot()['navigation'])
            if p.path=='/api/v1/ais/targets' and simulator: return self.send(simulator.snapshot()['targets'])
            if p.path=='/api/v1/navigation': return self.send({'valid':False,'source':None,'position':None,'heading':None,'cog':None,'sog':None})
            if p.path=='/api/v1/ais/targets': return self.send([])
            if p.path=='/api/v1/radio/events':
                try: return self.send(store.events(int(q['channel'][0]) if 'channel' in q else None,q.get('q',[''])[0]))
                except ValueError: return self.send({'error':'invalid channel'},400)
            return self.send({'error':'not found'},404)
        def do_PATCH(self):
            parts=urlsplit(self.path).path.split('/')
            if len(parts)!=7 or parts[1:5]!=['api','v1','radio','events'] or parts[6]!='status': return self.send({'error':'not found'},404)
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=4096: raise ValueError()
                status=json.loads(self.rfile.read(n))['status']; found=store.status(parts[5],status)
                return self.send({'updated':found},200 if found else 404)
            except (ValueError,KeyError,TypeError): return self.send({'error':'invalid request'},400)
    return Handler

def main():
    p=argparse.ArgumentParser(); p.add_argument('--port',type=int,default=8080); p.add_argument('--db',default='data/pmw.sqlite'); mode=p.add_mutually_exclusive_group(); mode.add_argument('--demo',action='store_true'); mode.add_argument('--nmea'); p.add_argument('--inbox',default='data/inbox.sqlite'); p.add_argument('--pluto-url'); p.add_argument('--device-id',default='pluto'); a=p.parse_args()
    Path(a.db).parent.mkdir(parents=True,exist_ok=True); s=Store(a.db)
    from .simulator import Simulator
    simulator=Simulator() if a.demo else None
    if a.demo: s.seed()
    receiver=None
    if a.nmea:
        from .nmea import Receiver
        import threading
        receiver=Receiver(a.nmea); threading.Thread(target=receiver.run,daemon=True).start()
    from .desktop_inbox import Inbox
    from .desktop_archive import DesktopArchive
    from .machine_client import MachineClient
    import threading,time
    Path(a.inbox).parent.mkdir(parents=True,exist_ok=True)
    inbox=Inbox(a.inbox)
    archive=DesktopArchive(inbox)
    feed={"state":"not_configured"}
    lock=threading.Lock()
    def feed_status():
        with lock:return dict(feed)
    def run_feed():
        client=MachineClient(a.pluto_url,inbox,a.device_id)
        while True:
            try:
                count=client.receive(stream=True)
                with lock:feed.update(state="connected",error=None)
                if not count:time.sleep(.25)
            except Exception as exc:
                with lock:feed.update(state="error",error=str(exc))
                time.sleep(1)
    if a.pluto_url:
        if a.demo:p.error("--demo and --pluto-url are mutually exclusive")
        feed["state"]="connecting"
        threading.Thread(target=run_feed,daemon=True).start()
    print(f'PMW: http://127.0.0.1:{a.port} (local web interface)',flush=True)
    ThreadingHTTPServer(('127.0.0.1',a.port),handler(s, simulator, receiver, archive, feed_status)).serve_forever()
if __name__=='__main__': main()
