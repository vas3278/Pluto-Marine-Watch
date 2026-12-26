"""Actual PMW pages/HTTP with deterministic response counters; no physical RF."""
import collections,json,os,tempfile,threading,sys,time
from pathlib import Path
from playwright.sync_api import sync_playwright
from pmw.receiver_log import ReceiverLog
from pmw.receiver_http import handler
from pmw.http_admission import BoundedHTTPServer
from pmw.admin_service import Admin,handler as admin_handler

def main():
 candidate=os.environ.get('PMW_UI_CANDIDATE')=='1'
 with tempfile.TemporaryDirectory() as d:
  log=ReceiverLog(Path(d)/'ring',1000000)
  admin=Admin(lambda _: (0,'is stopped'),lambda:None,recovery_path=None)
  admin.sample={'process_state':'stopped','system':{},'capture':None};admin.sample_at=time.monotonic()
  with BoundedHTTPServer(('127.0.0.1',0),handler(log),quiet_requests=True) as server, BoundedHTTPServer(('127.0.0.1',0),admin_handler(admin),quiet_requests=True) as adm:
   for s in (server,adm):threading.Thread(target=s.serve_forever,daemon=True).start()
   with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ['PMW_CHROMIUM'],args=['--no-sandbox','--disable-dev-shm-usage'])
    for width in (1280,360):
     page=browser.new_page(viewport={'width':width,'height':900})
     count=collections.Counter(); state={'cursor':10,'archive_id':'a','rows':[dict(id='event-1',kind='VOICE',frequency_hz=156800000,channel='16',device_id='pluto',status='complete',duration_ms=3000,playable=True)],'mode':'local','health_failed':False}
     page.on('request',lambda r:count.update([r.url.split('?')[0].split('/',3)[-1]]))
     def health(route):
      if state["health_failed"]:return route.fulfill(status=503,json={"error":"busy"})
      route.fulfill(json=dict(device_id='pluto',archive_id=state['archive_id'],archive=dict(latest=state['cursor'],floor=0,used_bytes=100,quota_bytes=16000000),archive_stale=False,mode=state['mode'],radio='adapter_connected',ais='waiting_signal',ais_requested=True,navigation='not_connected'))
     page.route('**/api/v1/health',health)
     page.route('**/api/v1/desktop/events*',lambda route:route.fulfill(json=state['rows']))
     page.route('**/api/v1/ais/targets',lambda route:route.fulfill(json=[]))
     page.goto(f'http://127.0.0.1:{server.server_port}')
     page.wait_for_function("document.querySelectorAll('#pmwEvents article').length===1")
     page.wait_for_timeout(11000)
     print(width,'candidate' if candidate else 'base','11s requests',json.dumps(dict(count),sort_keys=True),flush=True)
     if candidate:
      assert count['api/v1/simulation']==count['api/v1/navigation']==count['api/v1/radio/events']==0
      assert count['api/v1/desktop/events']==1
      assert count['api/v1/desktop/health']<=2
      # A health outage keeps journal and stops redundant expensive retries.
      state['health_failed']=True;before=count['api/v1/desktop/events']
      page.wait_for_function("document.querySelector('#archiveStatus').textContent.includes('нет связи')")
      assert page.evaluate("document.querySelector('#pmwEvents article').dataset.eventId==='event-1'")
      assert count['api/v1/desktop/events']==before
      state['health_failed']=False
      page.wait_for_function("document.querySelector('#archiveStatus').hidden")
      # Real cursor change forces refresh; same cursor with new archive ID clears.
      state['cursor']=11;state['rows']=[dict(state['rows'][0],id='event-2')]
      page.wait_for_function("document.querySelector('#pmwEvents article').dataset.eventId==='event-2'")
      state['archive_id']='b';state['rows']=[]
      page.wait_for_function("document.querySelector('#pmwEvents').textContent==='Нет записей PMW1'")
      # Hidden journal panel and tab produce no periodic traffic.
      page.evaluate("document.querySelector('[data-widget=log]').hidden=true")
      before=count['api/v1/desktop/events'];state['cursor']=12
      page.wait_for_timeout(3500);assert count['api/v1/desktop/events']==before
      page.evaluate("Object.defineProperty(document,'hidden',{value:true,configurable:true})")
      page.wait_for_timeout(500);old=sum(count.values());page.wait_for_timeout(4000);assert sum(count.values())==old
      page.evaluate("Object.defineProperty(document,'hidden',{value:false,configurable:true});document.dispatchEvent(new Event('visibilitychange'))")
      page.evaluate("document.querySelector('[data-widget=log]').hidden=false")
      state['mode']='simulation';page.wait_for_timeout(4000)
      assert count['api/v1/simulation']>0 and count['api/v1/radio/events']>0
      assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
     page.close()
     if candidate:
      for path,port,poll in [('/classic',server.server_port,'api/v1/health'),('/',adm.server_port,'api/status')]:
       page=browser.new_page(viewport={'width':width,'height':900});calls=collections.Counter();page.on('request',lambda r:calls.update([r.url.split('?')[0].split('/',3)[-1]]))
       page.goto(f'http://127.0.0.1:{port}{path}');page.wait_for_timeout(4500);assert calls[poll]>0
       page.evaluate("Object.defineProperty(document,'hidden',{value:true,configurable:true})")
       page.wait_for_timeout(500);old=sum(calls.values());page.wait_for_timeout(4500);assert sum(calls.values())==old
       page.evaluate("Object.defineProperty(document,'hidden',{value:false,configurable:true});document.dispatchEvent(new Event('visibilitychange'))")
       page.wait_for_timeout(500);assert calls[poll]>0 and sum(calls.values())>old
       assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
       print(width,path,'hidden/resume and layout PASS',flush=True);page.close()
    browser.close()
   server.shutdown();adm.shutdown()
if __name__=='__main__':main()
