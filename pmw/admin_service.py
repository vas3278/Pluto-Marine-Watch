"""Independent, USB-only PMW bench administration. No arbitrary commands."""
import argparse
import http.client
from http.server import BaseHTTPRequestHandler
import ipaddress
import json
import os
from pathlib import Path
import selectors
import re
import signal
import socket
import subprocess
import threading
import time
import zipfile

from .http_admission import BoundedHTTPServer
from . import iq_capture
from .archive_clear import clear_stopped_archive
from .archive_control import request_live_clear
from .time_sync import TimeSync
from .manual_navigation import ManualNavigation, position as manual_position
from .recovery import Journal,PATH as RECOVERY_PATH,eligible as recovery_eligible,failure_key as recovery_failure_key
from . import plan_store, plan_catalogs

COMMANDS = {
    "start": ("/usr/bin/pmw-bench-start",),
    "start_fm": ("/usr/bin/pmw-bench-start",),
    "start_fm_ais": ("/usr/bin/pmw-bench-start",),
    "start_calibrated": ("/usr/bin/pmw-bench-start",),
    "start_calibrated_ais": ("/usr/bin/pmw-bench-start",),
    "stop": ("/usr/bin/pmw-bench-stop",),
    "calibrate": ("/usr/bin/pmw-bench-calibrate", "--confirm-known-quiet"),
    "status": ("/usr/bin/pmw-bench-status",),
    "validate": ("/usr/bin/pmw-bench-calibrate", "--validate"),
}
LIMIT = 8192
FLOORS = Path("/run/pmw-bench/quiet-floors.json")

class ControllerCleanupPending(RuntimeError):
    def __init__(self, process):
        super().__init__("controller timed out; cleanup still pending, actions locked")
        self.process=process

def group_alive(pgid):
    # Linux procfs: ignore zombies which can no longer hold locks or perform IO.
    # No signal is sent here; if inspection fails, conservatively keep locked.
    try:
        for path in Path("/proc").iterdir():
            if not path.name.isdecimal():continue
            try:
                fields=(path/"stat").read_text().rsplit(")",1)[1].split()
                if int(fields[2])==pgid and fields[0] not in ("Z","X","x"):
                    return True
            except FileNotFoundError:continue
            except (OSError,ValueError,IndexError):return True
        return False
    except OSError:return True

def _run_fixed(command,env,timeout):
    end=time.monotonic()+timeout
    data=bytearray()
    truncated=False
    p=subprocess.Popen(command,stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                       cwd="/",env=env,start_new_session=True)
    try:
        with selectors.DefaultSelector() as sel:
            sel.register(p.stdout,selectors.EVENT_READ)
            while True:
                remain=end-time.monotonic()
                if remain<=0:raise TimeoutError("controller timeout")
                if not sel.select(remain):raise TimeoutError("controller timeout")
                block=os.read(p.stdout.fileno(),4096)
                if not block:break
                available=max(0,LIMIT-len(data))
                data.extend(block[:available])
                truncated |= len(block)>available
            rc=p.wait(timeout=max(0.1,end-time.monotonic()))
    except (TimeoutError,subprocess.TimeoutExpired):
        # Leader owns a fresh process group. Kill the group before reaping
        # the leader; a calibration capture inherits its lock, whereas the
        # intentionally detached receiver creates a separate session.
        try:os.killpg(p.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        try:p.wait(timeout=2)
        except subprocess.TimeoutExpired:raise ControllerCleanupPending(p)
        till=time.monotonic()+2
        while group_alive(p.pid) and time.monotonic()<till:time.sleep(.025)
        if group_alive(p.pid):raise ControllerCleanupPending(p)
        raise RuntimeError("controller timed out; controller group stopped, inspect actual state")
    finally:p.stdout.close()
    return rc,data.decode("utf-8","replace")+("\n[output capped]" if truncated else "")

def manual_stop_intent():
    try:Path("/run/pmw-bench/manual-stop").lstat();return True
    except FileNotFoundError:return False
    except OSError:return True

def run_command(action):
    internal=action in ("recovery_stop","recovery_start","recovery_start_calibrated","recovery_start_calibrated_ais","recovery_start_fm","recovery_start_fm_ais")
    if internal:action=action[len("recovery_"):]
    env={"PATH":"/usr/bin:/bin:/usr/sbin:/sbin","PYTHONPATH":"/opt/pmw",
         "LANG":"C","PYTHONDONTWRITEBYTECODE":"1"}
    if internal:env["PMW_RECOVERY_INTERNAL"]="1"
    if action in ("start_plan","start_plan_ais","start_plan_internal","start_plan_internal_ais"):
        env["PMW_PLAN_CANDIDATE"]="1"
        if "_internal" in action:env["PMW_RECOVERY_INTERNAL"]="1"
        action="start_fm_ais" if action.endswith("_ais") else "start_fm"
    if action in ("start_calibrated","start_calibrated_ais"):env["PMW_BENCH_CALIBRATED"]="1"
    if action in ("start_calibrated_ais","start_fm_ais"):env["PMW_AIS_DECODE"]="1"
    capture=re.fullmatch(r"capture_([1-9][0-9]{1,2})(_calibrated|_fm)?(_ais)?",action)
    if capture:
        seconds=int(capture.group(1))
        if not 10<=seconds<=300:raise ValueError("capture duration out of range")
        env["PMW_AIS_CAPTURE_SECONDS"]=str(seconds)
        if capture.group(2)=="_calibrated":env["PMW_BENCH_CALIBRATED"]="1"
        if capture.group(3):
            if not capture.group(2):raise ValueError("AIS requires adjustable SQL capture")
            env["PMW_AIS_DECODE"]="1"
        return _run_fixed(COMMANDS["start"],env,15)
    return _run_fixed(COMMANDS[action],env,70 if action=="calibrate" else 15)

def read_health():
    c=http.client.HTTPConnection("127.0.0.1",8091,timeout=0.35)
    try:
        c.request("GET","/api/v1/health")
        response=c.getresponse()
        data=response.read(32769)
        if response.status!=200 or len(data)>32768:
            raise OSError("receiver health unavailable")
        result=json.loads(data)
        if not isinstance(result,dict):raise ValueError("invalid health")
        return result
    finally:
        c.close()

def bounded_tail(path):
    try:
        with Path(path).open("rb") as f:
            f.seek(max(0,os.fstat(f.fileno()).st_size-4096))
            return f.read(4096).decode("utf-8","replace")
    except OSError:return None

def system_stats():
    out={}
    try:
        m={}
        for row in Path("/proc/meminfo").read_text().splitlines():
            field,rest=row.split(":",1)
            if field in ("MemTotal","MemAvailable"):m[field]=int(rest.split()[0])*1024
        if "MemTotal" in m and "MemAvailable" in m:
            out.update(memory_total=m["MemTotal"],memory_available=m["MemAvailable"])
    except (OSError,ValueError):pass
    try:out["uptime_seconds"]=int(float(Path("/proc/uptime").read_text().split()[0]))
    except (OSError,ValueError):pass
    try:out["load_average"]=list(os.getloadavg());out["cpu_count"]=os.cpu_count()
    except OSError:pass
    try:
        s=Path("/proc/stat").read_text().splitlines()[0].split()
        vals=list(map(int,s[1:9]))
        out["_cpu"]=[sum(vals),vals[3]+vals[4]]
    except (OSError,ValueError,IndexError):pass
    return out

class Admin:
    def __init__(self,run=run_command,health=read_health,interval=4,recovery_path=RECOVERY_PATH,stop_intent=manual_stop_intent,manual_navigation=None,time_sync=None,fm_sql=False,plans=None,activation_timeout=30):
        self.run,self.health,self.interval=run,health,interval
        self.fm_sql=bool(fm_sql)
        self.plans=plans if plans is not None else plan_store.PlanStore()
        self.activation_timeout=activation_timeout
        self.lock=threading.Lock()
        self.controller_gate=threading.RLock()
        self.closed=threading.Event()
        self.sample={}
        self.sample_at=None
        self.action=None
        self.worker=None
        self.monitor=None
        self.last_cpu=None
        self.last_pages=None
        self.cleanup_pending=[]
        self.capture_download=threading.Lock()
        self.recovery=Journal(recovery_path)
        self.recovery_cancel=False
        self.stop_intent=stop_intent
        self.time_sync=time_sync if time_sync is not None else TimeSync()
        self.manual_navigation=manual_navigation if manual_navigation is not None else ManualNavigation()
    def start(self):
        self.monitor=threading.Thread(target=self._monitor,daemon=True,name="admin-monitor")
        self.monitor.start()
    def close(self):
        self.closed.set()
    def snapshot(self,include_recovery_history=True):
        manual=self.manual_navigation.snapshot()
        clock=self.time_sync.snapshot()
        with self.lock:
            age=None if self.sample_at is None else int((time.monotonic()-self.sample_at)*1000)
            return dict(self.sample,sql_control_mode="fm_auto_v2" if self.fm_sql else "legacy",manual_navigation=manual,time_sync=clock,age_ms=age,stale=age is None or age>12000,
                        cleanup_pending=bool(self.cleanup_pending),recovery=self.recovery.snapshot(include_history=include_recovery_history),
                        action=None if self.action is None else dict(self.action))
    def probe(self):
        try:return self.health()
        except (OSError,ValueError,http.client.HTTPException):return None
    def controller(self):
        if not self.controller_gate.acquire(blocking=False):return "unknown"
        try:
            return self._controller()
        finally:self.controller_gate.release()
    def _controller(self):
        try:
            rc,msg=self.run("status")
            if rc==0 and "process exists" in msg:return "process_exists"
            if rc==0 and "is stopped" in msg:return "stopped"
            return "unknown"
        except ControllerCleanupPending as e:
            with self.lock:self.cleanup_pending.append(e.process)
            return "unknown"
        except (OSError,RuntimeError):return "unknown"
    def capture_status(self):
        try:return iq_capture.read_status()
        except (OSError,ValueError,TypeError):return {"state":"unknown","error":"capture metadata unavailable"}
    def _recover_stopped_capture(self):
        # A previous monitor observation of stopped is not authority to
        # truncate files: an action may already have launched a new owner.
        if not self.controller_gate.acquire(blocking=False):return
        try:
            if self._controller()!="stopped":return
            with self.lock:
                if self.action and self.action["state"]=="running":return
                cap=self.capture_status()
                if cap and cap.get("state") in iq_capture.ACTIVE:
                    try:iq_capture.fail_pending("receiver stopped unexpectedly")
                    except (OSError,ValueError):pass
        finally:self.controller_gate.release()
    def _monitor(self):
        while not self.closed.is_set():
            with self.lock:pending=list(self.cleanup_pending)
            cleared=[p for p in pending if p.poll() is not None and not group_alive(p.pid)]
            with self.lock:
                for p in cleared:
                    if p in self.cleanup_pending:self.cleanup_pending.remove(p)
                blocked=bool(self.cleanup_pending)
            h=self.probe()
            self.time_sync.observe(h)
            state="running" if h else ("unknown" if blocked else self.controller())
            stats=system_stats()
            cpu=stats.pop("_cpu",None)
            if cpu and self.last_cpu:
                total=cpu[0]-self.last_cpu[0]; idle=cpu[1]-self.last_cpu[1]
                if total>0 and 0<=idle<=total:stats["cpu_percent"]=round(100*(total-idle)/total,1)
            self.last_cpu=cpu
            now=time.monotonic()
            rate=None
            if h and type(h.get("dma_reader_pages_read")) is int and h.get("boot_id"):
                pages=h["dma_reader_pages_read"]
                old=self.last_pages
                if old and old[0]==h["boot_id"] and pages>=old[1] and now>old[2]:
                    rate=round((pages-old[1])/(now-old[2]),1)
                self.last_pages=(h["boot_id"],pages,now)
            else:self.last_pages=None
            cap=self.capture_status()
            if cap and cap.get("state") in iq_capture.ACTIVE and state=="stopped":
                self._recover_stopped_capture()
                cap=self.capture_status()
            self._consider_recovery(h,cap)
            plan_ais_available=None
            if self.fm_sql and state=="stopped":
                try:
                    active=self.plans.active()
                    plan_ais_available=plan_store.has_ais(active["preview"] if active else plan_store.FACTORY)
                except (OSError,ValueError,TypeError,KeyError):plan_ais_available=False
            info=dict(receiver=h,process_state=state,system=stats,pages_per_second=rate,capture=cap,plan_ais_available=plan_ais_available,
                      saved_floors_present=not self.fm_sql and FLOORS.is_file(),
                      boot_log=bounded_tail("/run/pmw-bench/boot.log"),
                      preflight_log=bounded_tail("/run/pmw-bench/last-preflight"))
            with self.lock:
                self.sample=info
                self.sample_at=time.monotonic()
            self.closed.wait(self.interval)
    def submit(self,request):
        if not isinstance(request,dict) or not isinstance(request.get("action"),str):
            raise ValueError("invalid action")
        a=request["action"]
        if a in ("time_sync_ais","time_sync_cancel","time_sync_reset"):
            if a=="time_sync_ais":
                if set(request)-{"action","browser_utc_ms"}:raise ValueError("invalid time sync fields")
                self.time_sync.arm(request.get("browser_utc_ms"))
            else:
                if set(request)!={"action"}:raise ValueError("invalid time sync cancellation")
                (self.time_sync.reset if a=="time_sync_reset" else self.time_sync.cancel)()
            return True
        if a in ("navigation_set","navigation_clear"):
            if a=="navigation_set":
                if set(request)!={"action","lat","lon"}:raise ValueError("invalid manual coordinates")
                point=manual_position(request["lat"],request["lon"])
            else:
                if set(request)!={"action"}:raise ValueError("invalid navigation clear")
                point=None
            # This independent RAM setting does not stop/restart the receiver,
            # cancel recovery, or acquire the controller/ingest lock.
            self.manual_navigation.write(point)
            return True
        modern=("plan_apply","start","start_fm_ais","restart_fm_ais","restart_fm","stop","capture","capture_clear","archive_clear")
        legacy=("start","start_calibrated","start_calibrated_ais","restart_calibrated_ais","restart_calibrated","stop","calibrate","capture","capture_clear","archive_clear")
        if a not in (modern if self.fm_sql else legacy):
            raise ValueError("unknown action")
        if a=="plan_apply":
            if set(request)!={"action","request","confirm_plan","ais"} or request["confirm_plan"] is not True or type(request["ais"]) is not bool:
                raise ValueError("explicit plan restart confirmation required")
            plan=plan_store.require_activatable(request["request"])
            if request["ais"] and not plan_store.has_ais(plan["preview"]):raise ValueError("AIS requires an AIS IQ route")
        elif a=="calibrate":
            if set(request)!={"action","confirm_known_quiet"} or request["confirm_known_quiet"] is not True:
                raise ValueError("explicit known quiet confirmation required")
        elif a=="archive_clear":
            if set(request)!={"action","confirm_clear_archive"} or request["confirm_clear_archive"] is not True:
                raise ValueError("explicit archive clear confirmation required")
        elif a=="capture":
            selected=request.get("routes");seconds=request.get("seconds")
            if (set(request)!={"action","routes","seconds"} or type(seconds) is not int or not 10<=seconds<=300 or not isinstance(selected,list) or
                    not 1<=len(selected)<=2 or any(type(f) is not int or f<=0 for f in selected) or
                    len(set(selected))!=len(selected)):
                raise ValueError("select one or two distinct digital frequencies")
        elif set(request)!={"action"}:raise ValueError("invalid action fields")
        cap=self.capture_status()
        with self.lock:
            if self.cleanup_pending:return False
            if self.action and self.action["state"]=="running":
                if a=="stop" and self.action["name"]=="recover_enobufs":
                    self.recovery_cancel=True
                    return True
                return False
            if cap and cap.get("state") in (*iq_capture.ACTIVE,"unknown") and a!="stop":return False
            if a=="archive_clear":
                h=self.sample.get("receiver") or {}
                ready=self.sample.get("process_state")=="stopped" or (self.sample.get("process_state")=="running" and h.get("archive_clear_capable") is True)
                if not ready or self.sample_at is None or time.monotonic()-self.sample_at>12:return False
            if a=="capture" and cap:return False
            if a=="capture_clear" and (not cap or cap.get("state") not in iq_capture.TERMINAL):return False
            # Capture management does not express an intention to stop RX.
            if a not in ("capture","capture_clear","archive_clear"):
                self.recovery.cancel_waiting("operator action: "+a)
            self.action={"name":a,"state":"running","message":""}
            selected,seconds=(plan["request"],request["ais"]) if a=="plan_apply" else (request.get("routes"),request.get("seconds"))
            self.worker=threading.Thread(target=self._execute,args=(a,selected,seconds),daemon=True,name="admin-action")
            self.worker.start()
            return True
    def _execute(self,a,selected=None,seconds=None):
        # The status command itself claims receiver.lock when stopped. Never
        # run it concurrently with a mutating controller command or verification.
        with self.controller_gate:
            with self.lock:
                if self.cleanup_pending:
                    self.action.update(state="error",message="controller cleanup pending")
                    return
            self._execute_locked(a,selected,seconds)
    def _execute_locked(self,a,selected=None,seconds=None):
        message=""
        ok=False
        try:
            if a=="plan_apply":
                message=self._apply_plan(selected,seconds);ok=True;return
            if a=="archive_clear":
                # No stop/restart. Running receiver owns the clear transaction.
                h=self.probe()
                if h is not None:
                    if h.get("archive_clear_capable") is not True:
                        raise RuntimeError("live archive clear not supported in this receiver state")
                    old=h.get("archive_id");boot=h.get("boot_id")
                    try:result=request_live_clear(boot)
                    except (OSError,ValueError,http.client.HTTPException):
                        result=dict(state="unknown")
                    if result.get("state")=="cleared":
                        ok=True
                        message="Архив очищен без остановки: "+str(result["cleared_records"])+" записей. Новые передачи продолжают записываться."
                        return
                    if result.get("state")=="unknown":
                        after=self.probe()
                        if after and after.get("boot_id")==boot and after.get("archive_id")!=old:
                            ok=True;message="Новая история подтверждена без остановки приёма.";return
                        raise RuntimeError("Очистка не подтверждена; проверьте состояние архива, не повторяйте сразу.")
                    raise RuntimeError("Очистка отложена: "+str(result.get("reason","receiver busy")))
                # Fixed stopped-only fallback retains the real wrapper flock.
                if self._controller()!="stopped" or self.probe() is not None:
                    raise RuntimeError("receiver stop not confirmed; archive not cleared")
                result=clear_stopped_archive()
                ok=True
                message=("Архив сообщений уже пуст." if result["already_empty"] else
                         "Архив сообщений очищен: "+str(result["cleared_records"])+" записей. Запустите приём вручную.")
                if not result["checkpoint"]:message+=" (Очистка подтверждена; checkpoint отложен.)"
                return
            if a=="capture_clear":
                if not self.capture_download.acquire(blocking=False):raise RuntimeError("capture download active")
                try:iq_capture.clear()
                finally:self.capture_download.release()
                ok=True;message="Capture files cleared.";return
            if a=="capture":
                message=self._capture_start(seconds,selected);ok=True;return
            if self.fm_sql:
                if a=="start_fm_ais":
                    active=self.plans.active()
                    if not plan_store.has_ais(active["preview"] if active else plan_store.FACTORY):
                        raise RuntimeError("active plan has no AIS IQ route")
                if a in ("restart_fm_ais","restart_fm"):
                    current=self.probe()
                    if not current or current.get("radio")!="adapter_connected" or current.get("squelch",{}).get("mode")!="fm_auto_v2":
                        raise RuntimeError("AIS restart requires running FM SQL receiver")
                    if a=="restart_fm_ais" and "digital_routes" in current and not any(
                        r.get("frequency_hz") in (161975000,162025000) for r in current["digital_routes"]):
                        raise RuntimeError("active plan has no AIS IQ route; receiver unchanged")
                    rc,output=self.run("stop")
                    if rc or self._controller()!="stopped":raise RuntimeError("receiver stop not confirmed")
                    a="start_fm_ais" if a=="restart_fm_ais" else "start_fm"
                if a=="start":a="start_fm"
            else:
                if a in ("restart_calibrated_ais","restart_calibrated"):
                    current=self.probe()
                    if not current or current.get("radio")!="adapter_connected" or not current.get("squelch",{}).get("enabled"):
                        raise RuntimeError("AIS restart requires running calibrated receiver")
                    rc,output=self.run("validate")
                    if rc:raise RuntimeError("Saved calibration invalid: "+output)
                    rc,output=self.run("stop")
                    if rc or self._controller()!="stopped":raise RuntimeError("receiver stop not confirmed")
                    a="start_calibrated_ais" if a=="restart_calibrated_ais" else "start_calibrated"
                # Normal operator start restores an existing, validated floor/settings.
                # Explicit recovery/capture modes are preserved independently.
                if a=="start" and FLOORS.is_file():
                    a="start_calibrated"
                if a in ("start_calibrated","start_calibrated_ais"):
                    rc,output=self.run("validate")
                    if rc:raise RuntimeError("Saved calibration invalid: "+output)
            rc,message=self.run(a)
            if rc:raise RuntimeError(message)
            deadline=time.monotonic()+30
            while time.monotonic()<deadline and not self.closed.is_set():
                if a=="stop":
                    if self.controller()=="stopped" and self.probe() is None:ok=True;break
                else:
                    h=self.probe()
                    if h and h.get("radio")=="adapter_connected":
                        if a in ("start_fm","start_fm_ais") and h.get("squelch",{}).get("mode")!="fm_auto_v2":
                            raise RuntimeError("requested FM SQL not enabled")
                        if a in ("calibrate","start_calibrated","start_calibrated_ais") and not h.get("squelch",{}).get("enabled"):
                            raise RuntimeError("receiver started but calibrated SQL not enabled")
                        if a in ("start_calibrated_ais","start_fm_ais"):
                            if h.get("ais_requested") is not True or h.get("ais_error"):
                                raise RuntimeError("receiver started but requested AIS decoder not enabled")
                            if h.get("ais") not in ("waiting_signal","receiving"):
                                self.closed.wait(.5);continue
                        if a in ("start_calibrated","start_fm") and h.get("ais_requested") is True:
                            raise RuntimeError("unexpected AIS mode")
                        ok=True;break
                    if h and h.get("radio")=="adapter_error":
                        raise RuntimeError(str(h.get("last_error") or "receiver adapter error"))
                self.closed.wait(0.5)
            if not ok:raise RuntimeError("receiver state not confirmed; inspect status")
        except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as e:
            if isinstance(e,ControllerCleanupPending):
                with self.lock:self.cleanup_pending.append(e.process)
            message=(message+"\n"+str(e))[-LIMIT:]
        finally:
            with self.lock:
                self.action.update(state="success" if ok else "error",message=message[-LIMIT:])
    def _verify_plan_start(self,config,old_boot,ais):
        till=time.monotonic()+self.activation_timeout
        while time.monotonic()<till and not self.closed.is_set():
            h=self.probe()
            if h and h.get("radio")=="adapter_error":
                raise RuntimeError(str(h.get("last_error") or "plan receiver error"))
            if h and h.get("radio")=="adapter_connected":
                if (not h.get("boot_id") or h["boot_id"]==old_boot or h.get("plan_id")!=config["plan_id"]
                    or h.get("hardware_channels")!=30 or h.get("dma_backend")!="native"
                    or h.get("squelch",{}).get("mode")!="fm_auto_v2" or h.get("ais_requested",False)!=ais
                    or h.get("dma_reader_sticky_errno") or h.get("ais_error")):
                    raise RuntimeError("new receiver plan/epoch/backend not confirmed")
                if h.get("dma_reader_pages_read",0)>0 and (not ais or h.get("ais") in ("waiting_signal","receiving")):
                    if self.stop_intent():raise RuntimeError("external stop requested")
                    return h
            self.closed.wait(.25)
        raise RuntimeError("new receiver plan readiness timeout")
    def _apply_plan(self,request,ais):
        # Runs under controller_gate. A staged candidate is not the normal
        # launch plan until verified; recovery and ordinary starts use active.
        old=self.probe()
        previous=self.plans.active()
        old_config=previous["preview"] if previous else plan_store.FACTORY
        if old is not None:
            if (old.get("radio")!="adapter_connected" or old.get("dma_backend")!="native" or
                old.get("plan_id")!=old_config["plan_id"] or old.get("squelch",{}).get("mode")!="fm_auto_v2"):
                raise RuntimeError("current plan/state not confirmed; refusing switch")
        elif self._controller()!="stopped" or self.probe() is not None:
            raise RuntimeError("receiver stop not confirmed")
        wanted=self.plans.stage(request)["preview"]
        stopped=False
        attempted=False
        try:
            if old is not None:
                rc,msg=self.run("recovery_stop")
                if rc or self._controller()!="stopped" or self.probe() is not None:
                    raise RuntimeError("old receiver stop not confirmed")
                if self.stop_intent():raise RuntimeError("external stop requested")
            stopped=True
            attempted=True
            cmd="start_plan_internal" if old is not None else "start_plan"
            rc,msg=self.run(cmd+("_ais" if ais else ""))
            if rc:raise RuntimeError("candidate start refused: "+msg)
            self._verify_plan_start(wanted,(old or {}).get("boot_id"),ais)
            self.plans.commit(wanted["plan_id"])
            return "План применён: "+str(wanted["channels"])+" маршрутов; новая эпоха, архив сохранён. RF чувствительность не проверена."
        except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as e:
            if not stopped or isinstance(e,ControllerCleanupPending):
                raise
            # The normal active plan is unchanged unless commit itself was
            # ambiguous. In that case do not attempt automatic rollback.
            active=self.plans.active()
            actual_active=(active["preview"] if active else plan_store.FACTORY)["plan_id"]
            if actual_active!=old_config["plan_id"]:
                raise RuntimeError(str(e)+"; active plan state changed; do not retry automatically")
            external_stop=self.stop_intent()
            h=self.probe()
            if h is not None and h.get("plan_id") not in (wanted["plan_id"],old_config["plan_id"]):
                raise RuntimeError(str(e)+"; unexpected receiver, not stopped")
            if attempted and self._controller()!="stopped":
                rc,msg=self.run("recovery_stop")
                if rc or self._controller()!="stopped" or self.probe() is not None:
                    raise RuntimeError(str(e)+"; candidate stop not confirmed")
            if old is not None and not external_stop and not self.closed.is_set():
                rc,msg=self.run("recovery_start_fm_ais" if old.get("ais_requested") else "recovery_start_fm")
                if rc:raise RuntimeError(str(e)+"; rollback start failed: "+msg)
                try:self._verify_plan_start(old_config,old.get("boot_id"),old.get("ais_requested",False))
                except (OSError,RuntimeError,ValueError) as rollback:
                    # Fail stopped if rollback failed (unless controller status
                    # itself is unknown; never claim stopped without proof).
                    rc,msg=self.run("stop")
                    if rc or self._controller()!="stopped":raise RuntimeError(str(e)+"; rollback failed, stop not confirmed: "+str(rollback))
                    raise RuntimeError(str(e)+"; rollback failed, receiver stopped: "+str(rollback))
                raise RuntimeError(str(e)+"; предыдущий план восстановлен")
            raise RuntimeError(str(e)+"; прежний план сохранён, приём остановлен")
        finally:
            self.plans.discard()
    def _consider_recovery(self,h,cap):
        with self.lock:
            if self.stop_intent():
                self.recovery.cancel_waiting("external manual stop")
                return
            if self.cleanup_pending or self.action and self.action["state"]=="running":return
            if not recovery_eligible(h,cap):
                if isinstance(h,dict) and (h.get("radio")=="adapter_connected" or
                    h.get("boot_id")!=self.recovery.data["last_boot"]):
                    self.recovery.cancel_waiting("receiver state changed")
                return
            if not self.recovery.consider(h):return
            self.recovery_cancel=False
            self.action={"name":"recover_enobufs","state":"running","message":"Native queue exhausted; gap length unknown"}
            self.worker=threading.Thread(target=self._recover,args=(dict(h),),daemon=True,name="admin-recovery")
            self.worker.start()
    def _recover(self,old):
        state="error";message="recovery not confirmed";external_handled=False
        with self.controller_gate:
            try:
                fresh=self.probe()
                if self.recovery_cancel or self.stop_intent() or not recovery_eligible(fresh,self.capture_status()) or recovery_failure_key(fresh)!=recovery_failure_key(old):
                    raise RuntimeError("receiver recovery eligibility changed")
                calibrated=old["squelch"]["enabled"];ais=old["ais_requested"]
                fm=old["squelch"].get("mode")=="fm_auto_v2"
                if self.fm_sql!=fm or fresh["squelch"].get("mode")!=old["squelch"].get("mode"):
                    raise RuntimeError("receiver SQL mode changed")
                if fresh["squelch"]["enabled"]!=calibrated or fresh["ais_requested"]!=ais:
                    raise RuntimeError("receiver mode changed")
                if calibrated and not fm:
                    rc,msg=self.run("validate")
                    if rc:raise RuntimeError("saved calibration invalid: "+msg)
                rc,msg=self.run("recovery_stop")
                if rc or self._controller()!="stopped":raise RuntimeError("receiver stop not confirmed")
                with self.lock:cancel=self.recovery_cancel or self.closed.is_set() or self.stop_intent()
                if cancel:
                    state="cancelled";message="Stopped by operator; no recovery restart"
                else:
                    rc,msg=self.run(("recovery_start_fm_ais" if ais else "recovery_start_fm") if fm else ("recovery_start_calibrated_ais" if ais else "recovery_start_calibrated" if calibrated else "recovery_start"))
                    if rc:raise RuntimeError(msg)
                    deadline=time.monotonic()+30
                    while time.monotonic()<deadline and not self.closed.is_set():
                        with self.lock:cancel=self.recovery_cancel or self.stop_intent()
                        if cancel:break
                        h=self.probe()
                        if h and h.get("radio")=="adapter_connected" and h.get("dma_backend")=="native" and h.get("dma_reader_pages_read",0)>0:
                            if (h.get("boot_id")==old["boot_id"] or h.get("plan_id")!=old["plan_id"]
                                or bool(h.get("squelch",{}).get("enabled"))!=calibrated
                                or h.get("squelch",{}).get("mode")!=old["squelch"].get("mode")
                                or (h.get("ais_requested") is True)!=ais or (ais and h.get("ais_error"))):
                                raise RuntimeError("restarted receiver mode/plan mismatch")
                            if ais and h.get("ais") not in ("waiting_signal","receiving"):
                                self.closed.wait(.5);continue
                            state="recovered";message="Receiver restarted in new epoch; loss unknown";break
                        if h and h.get("radio")=="adapter_error":
                            raise RuntimeError(str(h.get("last_error") or "restart failed"))
                        self.closed.wait(.5)
            except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as e:
                if isinstance(e,ControllerCleanupPending):
                    with self.lock:self.cleanup_pending.append(e.process)
                state="error";message=str(e)
            # Atomic with submit(stop): if stop was accepted before success is
            # published it wins even when the new receiver already started.
            while True:
                with self.lock:
                    cancel=self.recovery_cancel or (not external_handled and self.stop_intent())
                    if not cancel:
                        self.recovery.finish(state,message)
                        self.action.update(state="success" if state in ("recovered","cancelled") else "error",message=message[-LIMIT:])
                        return
                    self.recovery_cancel=False
                    external_handled=True
                    blocked=bool(self.cleanup_pending)
                try:
                    if blocked:raise RuntimeError("controller cleanup pending; stop not confirmed")
                    rc,msg=self.run("stop")
                    if rc or self._controller()!="stopped":raise RuntimeError("manual stop not confirmed")
                    state="cancelled";message="Stopped by operator; recovery cancelled"
                except (OSError,RuntimeError,subprocess.SubprocessError) as e:
                    if isinstance(e,ControllerCleanupPending):
                        with self.lock:self.cleanup_pending.append(e.process)
                    state="error";message=str(e)

    def _capture_start(self,seconds,selected):
        h=self.probe()
        if not h or h.get("radio")!="adapter_connected" or h.get("dma_backend")!="native":
            raise RuntimeError("capture requires running native receiver")
        calibrated=bool(h.get("squelch",{}).get("enabled"))
        fm=h.get("squelch",{}).get("mode")=="fm_auto_v2"
        if self.fm_sql!=fm:raise RuntimeError("receiver SQL mode mismatch")
        ais=h.get("ais_requested") is True
        if ais and not calibrated:raise RuntimeError("AIS requires calibrated receiver")
        if calibrated and not fm:
            rc,msg=self.run("validate")
            if rc:raise RuntimeError("saved calibration invalid: "+msg)
        if h.get("digital_sample_rate_hz")!=iq_capture.RATE:raise RuntimeError("unexpected digital IQ sample rate")
        routes=h.get("digital_routes",[])
        found=[]
        for f in selected:
            matches=[r for r in routes if r.get("frequency_hz")==f]
            if len(matches)!=1:raise RuntimeError("selected frequency is not a configured digital IQ route")
            if matches[0].get("processing_enabled") is False:
                raise RuntimeError("selected digital IQ route is temporarily disabled")
            found.append(matches[0])
        iq_capture.prepare(seconds,found,h.get("plan_id"))
        start_attempted=False
        try:
            rc,msg=self.run("stop")
            if rc:raise RuntimeError(msg)
            if self.controller()!="stopped":raise RuntimeError("receiver stop not confirmed")
            start_attempted=True
            command=f"capture_{seconds}"+("_fm" if fm else "_calibrated" if calibrated else "")+("_ais" if ais else "")
            rc,msg=self.run(command)
            if rc:raise RuntimeError(msg)
            till=time.monotonic()+35
            while time.monotonic()<till and not self.closed.is_set():
                cap=self.capture_status();new=self.probe()
                if cap and cap.get("state")=="error":raise RuntimeError(cap.get("error","capture error"))
                if new and new.get("radio")=="adapter_connected" and cap and cap.get("state") in ("recording","complete"):
                    if calibrated!=bool(new.get("squelch",{}).get("enabled")) or new.get("squelch",{}).get("mode")!=h.get("squelch",{}).get("mode") or ais!=(new.get("ais_requested") is True):raise RuntimeError("SQL/AIS mode changed")
                    return "IQ capture started; receiver running."
                if new and new.get("radio")=="adapter_error":raise RuntimeError(str(new.get("last_error") or "receiver error"))
                self.closed.wait(.5)
            raise RuntimeError("capture start not confirmed")
        except Exception as e:
            # Only finalize a prepared session if no ingest owner could have attached.
            cap=self.capture_status()
            verified_stopped=self.controller()=="stopped"
            try:
                if cap and cap.get("state") in iq_capture.ACTIVE and (not start_attempted or verified_stopped):
                    iq_capture.fail_pending(str(e))
            finally:
                # Restore ordinary receiver only if lock is verified free.
                # Never retry capture automatically or compete with a live child.
                if verified_stopped:self.run(("start_fm_ais" if ais else "start_fm") if fm else ("start_calibrated_ais" if ais else "start_calibrated" if calibrated else "start"))
            raise

class ZipDownloadBudget:
    """Bound ZIP transfer bandwidth and CPU; never build a second RAM image."""
    def __init__(self,admin,compressed):
        self.admin=admin
        self.compressed=compressed
        self.next_probe=0
        self.bytes_sent=0
        self.deadline=time.monotonic()+360
        self.started=time.monotonic()
        self.cpu_start=time.thread_time()
        self.stopped=False

    def check(self):
        now=time.monotonic()
        if now>=self.deadline:raise TimeoutError("ZIP download timeout")
        # A new start/recovery action immediately revokes the stopped fast path.
        if self.stopped:
            with self.admin.lock:
                starting=(self.admin.action or {}).get("state")=="running"
            if starting:raise OSError("receiver action during download")
        if not self.compressed or now<self.next_probe:return
        self.next_probe=now+.5
        h=self.admin.probe()
        if h is None:
            snapshot=self.admin.snapshot()
            if snapshot.get("process_state")=="stopped" and not snapshot.get("stale") and not (
                    snapshot.get("action") or {}).get("state")=="running":
                if self.admin.controller()!="stopped":
                    raise OSError("receiver stopped state unverified")
                self.stopped=True
                return
            raise OSError("receiver health unavailable during compression")
        if self.stopped:raise OSError("receiver started during download")
        age=h.get("dma_reader_stats_age_ms")
        if (h.get("dma_reader_queued",0)>=32 or h.get("dma_reader_sticky_errno",0)
                or (age is not None and age>=250)):
            raise OSError("receiver pressure: ZIP download interrupted")

    def pace(self):
        # Same maximum wire payload rate as the previous stored ZIP.
        # Compression worker is low-priority and limited to 12.5% CPU.
        if self.stopped:
            self.check();return
        now=time.monotonic()
        elapsed=now-self.started
        cpu=time.thread_time()-self.cpu_start
        target=max(self.bytes_sent/(65536/.055),cpu*8 if self.compressed else 0)
        while target-elapsed>0:
            time.sleep(min(target-elapsed,.1));self.check()
            elapsed=time.monotonic()-self.started
        time.sleep(.001);self.check()


def handler(admin):
    page=Path(__file__).with_name("admin.html").read_bytes()
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(3)
        def log_message(self,*args):pass
        def reply(self,code,body,kind="application/json",extra=None):
            if isinstance(body,dict):body=json.dumps(body,ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type",kind)
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Referrer-Policy","no-referrer")
            if extra:
                for k,v in extra.items():self.send_header(k,v)
            self.end_headers();self.wfile.write(body)
        def allowed_host(self):
            ip,port=self.server.server_address[:2]
            allowed={f"{ip}:{port}"}
            if ipaddress.ip_address(ip).is_loopback:allowed.add(f"localhost:{port}")
            hosts=self.headers.get_all("Host") or []
            return len(hosts)==1 and hosts[0] in allowed
        def do_GET(self):
            self.close_connection=True
            self.server.request_ready(self.connection)
            if not self.allowed_host():return self.reply(403,{"error":"untrusted host"})
            if self.path=="/":return self.reply(200,page,"text/html; charset=utf-8")
            if self.path in ("/plans","/admin_plans.js") and admin.fm_sql:
                name="admin_plans.html" if self.path=="/plans" else "admin_plans.js"
                return self.reply(200,Path(__file__).with_name(name).read_bytes(),"text/html; charset=utf-8" if self.path=="/plans" else "application/javascript")
            if self.path=="/api/plans/catalogues" and admin.fm_sql:
                return self.reply(200,{"limit":30,"catalogues":plan_catalogs.plan_rows()})
            if self.path=="/api/plans/library" and admin.fm_sql:
                try:
                    active=admin.plans.active()
                    return self.reply(200,{"saved":admin.plans.library(),"active":active["request"] if active else None,
                                            "plan_id":(active["preview"] if active else plan_store.FACTORY)["plan_id"]})
                except (OSError,ValueError,TypeError,KeyError):return self.reply(503,{"error":"RAM plans unavailable"})
            if self.path in ("/api/iq/capture.zip","/api/iq/capture-stored.zip"):
                return self.download_capture_zip(self.path=="/api/iq/capture.zip")
            if self.path in ("/api/iq/IQ1.iq24","/api/iq/IQ2.iq24","/api/iq/capture.json"):
                return self.download_capture(self.path.rsplit("/",1)[1])
            if self.path in ("/api/status","/api/diagnostics"):
                result=admin.snapshot(include_recovery_history=self.path.endswith("diagnostics"))
                result["admin_http"]=self.server.diagnostics()
                return self.reply(200,result,extra={"Content-Disposition":"attachment; filename=pmw-diagnostics.json"} if self.path.endswith("diagnostics") else None)
            return self.reply(404,{"error":"not found"})
        def download_capture_zip(self,compressed=True):
            if not admin.capture_download.acquire(blocking=False):
                return self.reply(409,{"error":"capture download busy"})
            entries=[]
            archive=None
            sent=False
            try:
                cap=admin.capture_status()
                if not cap or cap.get("state") not in iq_capture.TERMINAL:
                    return self.reply(409,{"error":"capture not finished"})
                rows=cap["channels"]
                if not 1<=len(rows)<=2 or [r["file"] for r in rows]!=list(iq_capture.FILES[:len(rows)]):
                    raise ValueError("invalid capture metadata")
                for row in rows:
                    count=row["samples"]
                    if (type(count) is not int or not 0<=count<=cap["expected_samples"] or
                            row["bytes"]!=count*6 or
                            (cap["state"]=="complete" and count!=cap["expected_samples"])):
                        raise ValueError("capture length mismatch")
                    fd=iq_capture.open_fixed(iq_capture.ROOT,row["file"],os.O_RDONLY)
                    size=os.fstat(fd).st_size
                    entries.append((row["file"],fd,size))
                    if size!=row["bytes"]:raise ValueError("capture length mismatch")
                fd=iq_capture.open_fixed(iq_capture.ROOT,iq_capture.STATUS,os.O_RDONLY)
                size=os.fstat(fd).st_size
                entries.append((iq_capture.STATUS,fd,size))
                if not 0<size<=16384 or json.loads(os.read(fd,16385))!=cap:
                    raise ValueError("capture metadata changed")
                os.lseek(fd,0,os.SEEK_SET)
                # With ASCII names, ZIP_STORED, a non-seekable sink and no
                # Zip64, each member adds 30+16+46 bytes plus two names.
                # A known length also makes interrupted downloads detectable.
                length=22+sum(size+92+2*len(name) for name,fd,size in entries)
                suffix="complete" if cap["state"]=="complete" else "partial"
                budget=ZipDownloadBudget(admin,compressed)
                budget.check()
                if compressed:self.protocol_version="HTTP/1.1"
                self.send_response(200);sent=True
                self.send_header("Content-Type","application/zip")
                if compressed:self.send_header("Transfer-Encoding","chunked")
                else:self.send_header("Content-Length",str(length))
                self.send_header("Content-Disposition",f"attachment; filename=pmw-iq-{suffix}.zip")
                self.send_header("Cache-Control","no-store")
                self.send_header("Connection","close");self.end_headers()
                try:os.setpriority(os.PRIO_PROCESS,0,5)
                except (AttributeError,OSError):pass
                class NonSeekable:
                    def write(_self,data):
                        if not data:return 0
                        if compressed:
                            self.wfile.write(("%x\r\n"%len(data)).encode("ascii"))
                        n=self.wfile.write(data)
                        if compressed:self.wfile.write(b"\r\n")
                        budget.bytes_sent+=n
                        return n
                    def flush(_self):self.wfile.flush()
                archive=zipfile.ZipFile(NonSeekable(),"w",compression=zipfile.ZIP_STORED,allowZip64=False)
                for name,fd,size in entries:
                    info=zipfile.ZipInfo(name);info.file_size=size
                    if compressed:
                        info.compress_type=zipfile.ZIP_DEFLATED
                        info._compresslevel=1
                    with archive.open(info,"w") as member:
                        remaining=size
                        while remaining:
                            budget.check()
                            chunk=os.read(fd,min(65536,remaining))
                            if not chunk:raise OSError("capture file truncated")
                            member.write(chunk);remaining-=len(chunk)
                            if remaining and name!=iq_capture.STATUS:budget.pace()
                budget.check()
                archive.close();archive=None
                # A missing final HTTP chunk is a detectable interrupted transfer.
                if compressed:self.wfile.write(b"0\r\n\r\n")
            except (OSError,ValueError,TypeError,KeyError,zipfile.BadZipFile):
                if archive is not None:
                    # Do not finalize an interrupted ZIP with an apparently
                    # valid central directory and an incomplete member.
                    archive.fp=None
                if not sent:
                    try:return self.reply(409,{"error":"capture files unavailable or invalid length"})
                    except OSError:pass
            finally:
                for _,fd,_ in entries:os.close(fd)
                admin.capture_download.release()
        def download_capture(self,name):
            if not admin.capture_download.acquire(blocking=False):
                return self.reply(409,{"error":"capture download busy"})
            fd=None
            sent=False
            try:
                cap=admin.capture_status()
                if not cap or cap.get("state") not in iq_capture.TERMINAL:
                    return self.reply(409,{"error":"capture not finished"})
                fd=iq_capture.open_fixed(iq_capture.ROOT,name,os.O_RDONLY)
                size=os.fstat(fd).st_size
                expected=(size if name==iq_capture.STATUS else next(r["bytes"] for r in cap["channels"] if r["file"]==name))
                if size!=expected:return self.reply(409,{"error":"capture length mismatch"})
                self.send_response(200);sent=True
                self.send_header("Content-Type","application/json" if name==iq_capture.STATUS else "application/octet-stream")
                self.send_header("Content-Length",str(size))
                self.send_header("Content-Disposition",f"attachment; filename={name}")
                self.send_header("Cache-Control","no-store");self.end_headers()
                try:os.setpriority(os.PRIO_PROCESS,0,5)
                except (AttributeError,OSError):pass
                end=time.monotonic()+240
                while size:
                    if time.monotonic()>=end:break
                    data=os.read(fd,min(65536,size))
                    if not data:break
                    self.wfile.write(data);size-=len(data)
                    if size and name!=iq_capture.STATUS:time.sleep(.055)
            except (OSError,ValueError,KeyError,StopIteration):
                if not sent:
                    try:return self.reply(409,{"error":"capture file unavailable"})
                    except OSError:pass
            finally:
                if fd is not None:os.close(fd)
                admin.capture_download.release()
        def do_POST(self):
            self.close_connection=True
            plan=self.path in ("/api/plans/validate","/api/plans/save","/api/plans/delete","/api/plans/apply") and admin.fm_sql
            if self.path!="/api/action" and not plan:return self.reply(404,{"error":"not found"})
            if (not self.allowed_host() or self.headers.get_all("Origin")!=["http://"+self.headers["Host"]] or
                    self.headers.get_all("X-PMW-Admin")!=["1"]):
                return self.reply(403,{"error":"local admin request required"})
            ls=self.headers.get_all("Content-Length") or []
            if self.headers.get("Transfer-Encoding") or len(ls)!=1 or not ls[0].isascii() or not ls[0].isdecimal() or len(ls[0])>5 or int(ls[0])>(plan_store.MAX_PREVIEW_BYTES if plan else 256):
                return self.reply(400,{"error":"invalid length"})
            if self.headers.get_content_type()!="application/json":return self.reply(415,{"error":"JSON required"})
            try:
                raw=self.rfile.read(int(ls[0]));self.server.request_ready(self.connection)
                if len(raw)!=int(ls[0]):raise ValueError("incomplete body")
                value=json.loads(raw)
                if plan:
                    if not isinstance(value,dict):raise ValueError("invalid plan request")
                    if self.path=="/api/plans/validate":
                        return self.reply(200,plan_store.validate(value))
                    if self.path=="/api/plans/save":
                        if set(value)!={"name","request"}:raise ValueError("invalid saved plan")
                        admin.plans.save(value["name"],value["request"]);return self.reply(200,{"saved":True})
                    if self.path=="/api/plans/delete":
                        if set(value)!={"name"}:raise ValueError("invalid delete plan request")
                        admin.plans.delete(value["name"]);return self.reply(200,{"deleted":True})
                    if set(value)!={"request","confirm_plan","ais"}:raise ValueError("invalid apply plan request")
                    value=dict(value,action="plan_apply")
                good=admin.submit(value)
            except (ValueError,TypeError,RecursionError,KeyError) as e:return self.reply(400,{"error":str(e) if plan else "invalid action or confirmation"})
            except OSError:return self.reply(503,{"error":"RAM setting unavailable"})
            return self.reply(202 if good else 409,{"accepted":good})
    return Handler

class USBServer(BoundedHTTPServer):
    def __init__(self,address,request_handler,interface):
        self.interface=interface
        super().__init__(address,request_handler,max_workers=4,prelude_timeout=3,quiet_requests=True)
    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_BINDTODEVICE,self.interface.encode()+b"\0")
        super().server_bind()

def main():
    p=argparse.ArgumentParser(description="Independent PMW USB admin")
    p.add_argument("--bind",required=True)
    p.add_argument("--port",default=8092,type=int)
    args=p.parse_args()
    addr=ipaddress.IPv4Address(args.bind)
    if addr.is_unspecified or addr.is_loopback or addr.is_multicast or not addr.is_private:
        p.error("explicit private USB IPv4 required")
    if args.port<1024 or args.port>65535:p.error("invalid port")
    admin=Admin(fm_sql=True)
    with USBServer((str(addr),args.port),handler(admin),"usb0") as server:
        admin.start()
        try:server.serve_forever()
        finally:admin.close()

if __name__=="__main__":main()
