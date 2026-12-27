"""Actual Chromium live PCM scheduling test. No physical RF latency claim."""
import os,queue,struct,tempfile,threading,time
from pathlib import Path
from playwright.sync_api import sync_playwright
from pmw.receiver_log import ReceiverLog
from pmw.receiver_service import ReceiverService
from pmw.plan_builder import build,factory_request
from pmw.receiver_http import handler
from pmw.http_admission import BoundedHTTPServer

INIT="""(() => {
 window.testStarts=[];
 const original=AudioBufferSourceNode.prototype.start;
 AudioBufferSourceNode.prototype.start=function(when,...args){
  if(this.buffer){
   const data=this.buffer.getChannelData(0);let peak=0;
   for(const v of data)peak=Math.max(peak,Math.abs(v));
   window.testStarts.push({peak,scheduled:Date.now()+Math.max(0,(when-this.context.currentTime)*1000),length:data.length,when,rate:this.playbackRate.value});
  }
  return original.call(this,when,...args);
 };
})()"""

def main():
 req=factory_request(standard_capacity=30)
 cfg=build(req,allow_extended_tuning=True,standard_capacity=30)
 voice=[r["frequency_hz"] for r in cfg["routes"] if r["kind"]=="voice"]
 f=voice[0]
 with tempfile.TemporaryDirectory() as d:
  log=ReceiverLog(Path(d)/"ring",1000000)
  svc=ReceiverService(log,req,standard_capacity=30)
  svc.state="adapter_connected"
  svc.live.set_idle_retention(False)
  pressure={"dma_reader_queued":0}
  def health():return dict(svc.snapshot(),dma_reader_backend="native",dma_reader_stats_age_ms=0,**pressure)
  # A real HTTP live publication loop; synthetic impulses are timestamped
  # at publication, not derived from audio device/air timing.
  tasks=queue.Queue();ticks={};done=threading.Event();stall=threading.Event()
  subscriptions=[];jitter=threading.Event();read_count=0
  subscribe=svc.live.subscribe_selected
  def selected(frequency):
   subscriptions.append(frequency);return subscribe(frequency)
  svc.live.subscribe_selected=selected
  original=svc.live.read_selected
  def read(*a,**kw):
   nonlocal read_count
   if stall.is_set():stall.clear();time.sleep(.65)
   if jitter.is_set():
    read_count+=1
    if read_count%23==8:time.sleep(.075)
   return original(*a,**kw)
  svc.live.read_selected=read
  def producer():
   burst=[];deadline=time.monotonic()
   while not done.is_set():
    if not burst:
     try:
      amp=tasks.get_nowait();burst=[amp,3000,3500,4000]
     except queue.Empty:pass
    if burst:
     amp=burst.pop(0)
     if amp>=15000:ticks[amp]=time.time()*1000
     block=struct.pack("<h",amp)+struct.pack("<h",2000)*639
     svc.live.publish_many([(f,block,True)]+[(other,b"\x00\x01"*640,False) for other in voice[1:]])
    else:svc.live.publish_many([(f,struct.pack("<h",800)*640,False)]+[(other,b"\x00\x01"*640,False) for other in voice[1:]])
    deadline+=.04
    done.wait(max(0,deadline-time.monotonic()))
  threading.Thread(target=producer,daemon=True).start()
  with BoundedHTTPServer(("127.0.0.1",0),handler(log,receiver_config=cfg,live=svc.live,status_provider=health,
             metric_provider=svc.metric_snapshot,squelch_provider=svc.squelch_settings,receiver_priority=True,continuous_live=True,tail_seconds=.5),quiet_requests=True) as server:
   threading.Thread(target=server.serve_forever,daemon=True).start()
   try:
    with sync_playwright() as pw:
     browser=pw.chromium.launch(executable_path=os.environ["PMW_CHROMIUM"],args=["--no-sandbox","--disable-dev-shm-usage","--autoplay-policy=no-user-gesture-required"])
     for width in (1280,360):
      page=browser.new_page(viewport={"width":width,"height":900})
      page.add_init_script(INIT);errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
      page.goto(f"http://127.0.0.1:{server.server_port}/")
      page.wait_for_function("window.localReceiverLive?.() && document.querySelectorAll('.channelRow').length===30")
      page.locator("#autoStart").click()
      page.wait_for_function("document.querySelector('#autoStart').getAttribute('aria-pressed')==='true'")
      card=page.locator(f".channelRow[data-frequency='{f}']")
      card.get_by_role("button",name="Прямой эфир",exact=False).click()
      page.wait_for_function("document.querySelector('#liveStatus').textContent.includes('SQL закрыт')")
      assert page.locator("#autoStart").get_attribute("aria-pressed")=="false"
      lags=[]
      for amp in (20000,25000):
       tasks.put(amp)
       page.wait_for_function("amp=>window.testStarts.some(x=>Math.abs(x.peak-amp/32768)<0.001)",arg=amp,timeout=5000)
       scheduled=page.evaluate("amp=>window.testStarts.find(x=>Math.abs(x.peak-amp/32768)<0.001).scheduled",amp)
       lag=scheduled-ticks[amp];lags.append(round(lag,1))
       assert -10<=lag<=350,(lag,amp)
       page.wait_for_timeout(150)
      before=page.evaluate("window.livePlaybackDiagnostics().gaps")
      subscriptions_before=len(subscriptions)
      stall.set()
      page.wait_for_timeout(1100)
      assert page.evaluate("window.livePlaybackDiagnostics().gaps")==before, page.evaluate("window.livePlaybackDiagnostics()")
      assert len(subscriptions)==subscriptions_before
      page.wait_for_function("document.querySelector('#liveStatus').textContent.includes('SQL закрыт')",timeout=5000)
      tasks.put(28000)
      page.wait_for_function("window.testStarts.some(x=>Math.abs(x.peak-28000/32768)<0.001)",timeout=5000)
      scheduled=page.evaluate("window.testStarts.find(x=>Math.abs(x.peak-28000/32768)<0.001).scheduled")
      lag=scheduled-ticks[28000];lags.append(round(lag,1));assert -10<=lag<=350,lag
      before=page.evaluate("window.livePlaybackDiagnostics().gaps")
      pressure["dma_reader_queued"]=100
      page.wait_for_function("n=>window.livePlaybackDiagnostics().gaps>n",arg=before,timeout=5000)
      page.wait_for_timeout(1000)
      assert page.evaluate("window.livePlaybackDiagnostics().gaps")==before+1
      assert len(subscriptions)==subscriptions_before
      pressure["dma_reader_queued"]=0
      page.wait_for_function("document.querySelector('#liveStatus').textContent.includes('SQL закрыт')",timeout=5000)
      # Force an unrealistic accumulated network burst; it must not queue
      # seconds of historical sound or alter stored records.
      before=page.evaluate("window.livePlaybackDiagnostics().gaps")
      archive_before=log.bounds()
      for _ in range(60):svc.live.publish(f,struct.pack("<h",5000)*160,True)
      page.wait_for_function("n=>window.livePlaybackDiagnostics().gaps>n",arg=before,timeout=5000)
      page.wait_for_function("document.querySelector('#liveStatus').textContent.includes('SQL закрыт')",timeout=5000)
      assert log.bounds()==archive_before
      before_mode=page.evaluate("window.livePlaybackDiagnostics().gaps")
      raw_start=page.evaluate("window.testStarts.length")
      page.locator("#liveBypass").check()
      page.wait_for_function("document.querySelector('#liveStatus').textContent.includes('без SQL')",timeout=5000)
      page.wait_for_function("n=>window.testStarts.slice(n).some(x=>Math.abs(x.peak-800/32768)<.001)",arg=raw_start,timeout=5000)
      page.wait_for_timeout(400)  # previous SQL stream has time to release its worker
      assert page.evaluate("window.livePlaybackDiagnostics().gaps")==before_mode
      subscriptions_before=len(subscriptions)
      raw_start=page.evaluate("window.testStarts.length")
      jitter.set()
      page.wait_for_timeout(5000)
      jitter.clear()
      raw=page.evaluate("n=>window.testStarts.slice(n)",raw_start)
      assert len(raw)>100, len(raw)
      assert page.evaluate("window.livePlaybackDiagnostics().gaps")==before_mode,page.evaluate("window.livePlaybackDiagnostics()")
      assert len(subscriptions)==subscriptions_before
      assert all(abs(raw[i]['when']-raw[i-1]['when']-raw[i-1]['length']/16000/raw[i-1]['rate'])<1e-6 for i in range(1,len(raw))),"raw PCM scheduling not contiguous"
      before=page.evaluate("window.livePlaybackDiagnostics().gaps")
      subscriptions_before=len(subscriptions)
      stall.set()
      page.wait_for_function("n=>window.livePlaybackDiagnostics().gaps>n",arg=before,timeout=5000)
      page.wait_for_function("document.querySelector('#liveStatus').textContent.includes('без SQL')",timeout=5000)
      assert len(subscriptions)==subscriptions_before
      diag=page.evaluate("window.livePlaybackDiagnostics()")
      assert diag["maxQueuedMs"]<=300 and diag["maxEstimatedLagMs"]<=350,diag
      with page.expect_download() as downloaded:
       page.locator("#liveDiagnosticsExport").click()
      import json
      report=json.loads(downloaded.value.path().read_text())
      assert report['scheduler']=='pmw-live-scheduler-v3-diagnostics' and len(report['recentFaults'])<=32 and report['frames']>0
      assert not errors,errors
      assert not svc.live.records, "selected live must not retain global voice backlog"
      assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
      page.locator("#autoStart").click()
      page.wait_for_function("window.livePlaybackDiagnostics().frequency===null && document.querySelector('#autoStart').getAttribute('aria-pressed')==='true'")
      page.locator("#autoStop").click()
      # Archive navigation returns to true selected live, not archive Auto.
      event=dict(device_id="pluto",boot_id="fixture",event_id="history-"+str(width),frequency_hz=f,channel=1)
      log.append(dict(event,type="EVENT_START",sequence=0,monotonic_sample_index=0,trigger_sample_index=1600,preroll_samples=1600))
      log.append(dict(event,type="AUDIO",sequence=1,monotonic_sample_index=0,codec="pcm_s16le",sample_rate_hz=16000,channels=1),struct.pack("<h",1000)*3200)
      log.append(dict(event,type="EVENT_END",sequence=2,monotonic_sample_index=3200,sample_count=3200,reason="squelch"))
      card.get_by_role("button",name="Архив канала",exact=False).click()
      page.wait_for_function("document.querySelector('#player').src.includes('presentation=1')")
      page.locator("#historyLive").click()
      page.wait_for_function("f=>window.livePlaybackDiagnostics().frequency===f && document.querySelector('#autoStart').getAttribute('aria-pressed')==='false'",arg=f)
      page.locator("#autoStop").click()
      if os.getenv("PMW_BROWSER_SCREENSHOTS"):page.screenshot(path=str(Path(os.environ["PMW_BROWSER_SCREENSHOTS"])/f"direct-live-{width}.png"),full_page=True)
      print(width,"PASS software scheduled publication→output ms",lags,"max queued",round(diag["maxQueuedMs"],1),"gaps",diag["gaps"])
      page.close()
     browser.close()
   finally:done.set();server.shutdown()

if __name__=="__main__":main()
