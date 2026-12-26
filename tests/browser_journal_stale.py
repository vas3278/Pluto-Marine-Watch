import os,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
from pmw.receiver_log import ReceiverLog
from pmw.receiver_http import handler
from pmw.http_admission import BoundedHTTPServer

def main():
 with tempfile.TemporaryDirectory() as d:
  log=ReceiverLog(Path(d)/'ring',1000000)
  with BoundedHTTPServer(('127.0.0.1',0),handler(log),quiet_requests=True) as server:
   threading.Thread(target=server.serve_forever,daemon=True).start()
   with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('PMW_CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox','--disable-dev-shm-usage'])
    for width in (1280,360):
     page=browser.new_page(viewport={'width':width,'height':900})
     rows=[dict(id=str(n),frequency_hz=156800000 if n%2 else 156850000,kind='VOICE',channel='16',device_id='pluto',status='complete',duration_ms=3000,playable=True) for n in range(24)]
     mode={'value':'ok','held':None,'requests':0}
     def intercepted(route):
      mode['requests']+=1
      if mode['value']=='busy':return route.fulfill(status=503,json={'error':'receiver_busy'})
      if mode['value']=='held':mode['held']=route;return
      data=[] if mode['value']=='empty' else rows
      from urllib.parse import urlparse,parse_qs
      f=parse_qs(urlparse(route.request.url).query).get('frequency_hz')
      if f:data=[r for r in data if r['frequency_hz']==int(f[0])]
      route.fulfill(json=data)
     page.route('**/api/v1/desktop/events*',intercepted)
     page.goto(f'http://127.0.0.1:{server.server_port}')
     page.wait_for_function("document.querySelectorAll('#pmwEvents article').length===24")
     page.evaluate("window.firstCard=document.querySelector('#pmwEvents article');document.querySelector('#pmwEvents').closest('.content').scrollTop=200")
     page.evaluate("window.scrollBefore=document.querySelector('#pmwEvents').closest('.content').scrollTop")
     mode['value']='busy';page.evaluate("desktopEvents()")
     page.wait_for_function("document.querySelector('#archiveStatus').textContent.includes('занят')")
     assert page.evaluate("document.querySelectorAll('#pmwEvents article').length===24 && document.querySelector('#pmwEvents article')===window.firstCard")
     mode['value']='ok';page.wait_for_timeout(1100);page.evaluate("desktopEvents()")
     page.wait_for_function("document.querySelector('#archiveStatus').hidden")
     assert page.evaluate("document.querySelector('#pmwEvents article')===window.firstCard")
     assert page.evaluate("Math.abs(document.querySelector('#pmwEvents').closest('.content').scrollTop-window.scrollBefore)<3")
     page.evaluate("window.firstControl=window.firstCard.querySelector('button');window.firstControl.focus({preventScroll:true})")
     rows.insert(0,dict(rows[0],id='new'))
     page.evaluate("desktopEvents()")
     page.wait_for_function("document.querySelectorAll('#pmwEvents article').length===25")
     assert page.evaluate("document.querySelectorAll('#pmwEvents article')[1]===window.firstCard && document.activeElement===window.firstControl")
     rows.pop(0)
     # One pending old scope; new channel selection can't render an old response.
     mode['value']='held';page.evaluate("void desktopEvents()");page.wait_for_timeout(100)
     assert mode['held'] is not None
     page.evaluate("const s=document.querySelector('#ch');if(![...s.options].some(o=>o.value==='156800000'))s.add(new Option('test','156800000'));s.value='156800000';s.dispatchEvent(new Event('change'))")
     mode['value']='ok'; mode['held'].fulfill(json=rows)
     page.wait_for_function("document.querySelector('#archiveStatus').hidden && document.querySelectorAll('#pmwEvents article').length===12")
     assert page.evaluate("[...document.querySelectorAll('#pmwEvents article')].every(c=>c.textContent.includes('156.800'))")
     mode['value']='empty';page.evaluate("desktopEvents()")
     page.wait_for_function("document.querySelector('#pmwEvents').textContent==='Нет записей PMW1' && document.querySelector('#archiveStatus').hidden")
     assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
     print(width,'success→503→success identity, old-filter response, confirmed empty and narrow width PASS')
     page.close()
    browser.close()
   server.shutdown()
if __name__=='__main__':main()
