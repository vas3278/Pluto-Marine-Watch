"""Actual administration entry point with real HTTP, simulated controller; no hardware."""
import os,tempfile,threading,time
from pathlib import Path
from playwright.sync_api import sync_playwright
from pmw.admin_service import Admin,handler
from pmw.http_admission import BoundedHTTPServer
from pmw import plan_store

with tempfile.TemporaryDirectory() as d:
    store=plan_store.PlanStore(Path(d)/'plans')
    h=[None];calls=[]
    def run(a):
        calls.append(a)
        if a=='status':return 0,'PMW bench is stopped.' if h[0] is None else 'process exists'
        if a in ('start_plan','start_plan_internal'):
            h[0]=dict(radio='adapter_connected',boot_id=str(len(calls)),plan_id=store.candidate()['preview']['plan_id'],hardware_channels=30,dma_backend='native',squelch={'mode':'fm_auto_v2'},ais_requested=False,dma_reader_pages_read=2)
            return 0,'started'
        if a=='recovery_stop':h[0]=None;return 0,'stopped'
        raise AssertionError(a)
    a=Admin(run,lambda:h[0],fm_sql=True,plans=store,recovery_path=None,stop_intent=lambda:False,interval=.1)
    a.capture_status=lambda:None
    a.sample=dict(process_state='stopped',receiver=None,system={});a.sample_at=time.monotonic()
    server=BoundedHTTPServer(('127.0.0.1',0),handler(a),quiet_requests=True)
    thread=threading.Thread(target=server.serve_forever);thread.start()
    try:
        with sync_playwright() as pw:
            b=pw.chromium.launch(executable_path=os.environ.get('PMW_CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox','--disable-dev-shm-usage'])
            for width in (1280,360):
                page=b.new_page(viewport={'width':width,'height':900})
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.on('dialog',lambda dialog:dialog.accept())
                page.goto(f'http://127.0.0.1:{server.server_port}/')
                page.locator('a[href="/plans"]').click()
                page.wait_for_function("document.querySelector('#draft').rows.length>0")
                page.select_option('#group','ham2')
                page.click('#loadPreset');page.check('#extended');page.click('#validate')
                page.wait_for_function("document.querySelector('#analysis').textContent.includes('30 / 30')")
                assert page.locator('#draft tr').count()==30
                assert page.locator('#ais').is_disabled()
                page.fill('#name','Test HAM '+str(width));page.click('#savePlan')
                page.wait_for_function("document.querySelector('#notice').textContent.includes('Сохранено')")
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'),page.evaluate("Array.from(document.querySelectorAll('body *')).filter(x=>x.getBoundingClientRect().right>innerWidth+1 ).map(x=>[x.tagName,x.id,x.className,x.getBoundingClientRect().right]).slice(0,40)")
                if width==1280:
                    page.click('#apply');page.wait_for_function("document.querySelector('#applyStatus').textContent.includes('success')")
                    assert store.active()['preview']['channels']==30
                    assert calls.count('start_plan')==1
                    a.sample=dict(process_state='running',receiver=h[0],system={});a.sample_at=time.monotonic()
                page.click('#clearDraft');page.fill('#gridStart','145.250');page.fill('#gridEnd','145.300');page.click('#addGrid')
                assert page.locator('#draft tr').count()==3
                page.fill('#gridEnd','145.3125');page.click('#addGrid')
                assert 'не попадает' in page.locator('#notice').inner_text()
                assert not errors,errors
                page.close()
                print(width,'PASS actual admin link, catalogue, exact HAM, validation, save, apply confirmation, grid, no viewport overflow')
            b.close()
    finally:server.shutdown();server.server_close();thread.join()
