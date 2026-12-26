"""Actual PMW main page / local HTTP fixture, real WMM JS, deterministic targets."""
import os,tempfile,threading,collections
from pathlib import Path
from playwright.sync_api import sync_playwright
from pmw.receiver_log import ReceiverLog
from pmw.receiver_http import handler
from pmw.http_admission import BoundedHTTPServer

def main():
 with tempfile.TemporaryDirectory() as d:
  db=ReceiverLog(Path(d)/'ring',1000000)
  with BoundedHTTPServer(('127.0.0.1',0),handler(db),quiet_requests=True) as server:
   threading.Thread(target=server.serve_forever,daemon=True).start()
   with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ['PMW_CHROMIUM'],args=['--no-sandbox','--disable-dev-shm-usage'])
    for width in (1280,360):
     page=browser.new_page(viewport={'width':width,'height':900})
     count=collections.Counter()
     page.on('request',lambda r:count.update([r.url.split('?')[0].split('/',3)[-1]]))
     manual=dict(valid=True,position=dict(lat=60,lon=24),source='manual',magnetic_heading=None,cog=None,sog=None,
                 position_fresh=False,heading_fresh=False,cog_fresh=False,sog_fresh=False)
     state={'fix':manual,'failed':False}
     targets=[
       dict(mmsi='123456700',name='NORTH',position=dict(lat=60.015,lon=24),stale=False,position_age_seconds=1,cog=90,sog=5),
       dict(mmsi='123456701',name='EAST',position=dict(lat=60,lon=24.03),stale=False,position_age_seconds=2),
       dict(mmsi='123456702',name='NEAR OWN',position=dict(lat=60,lon=24),stale=False,position_age_seconds=3),
       dict(mmsi='123456703',name='OLD',position=dict(lat=60.02,lon=24.01),stale=True,position_age_seconds=181),
       dict(mmsi='273262704',name='NAME ONLY',position=None,stale=True,position_age_seconds=None),
       *[dict(mmsi=str(273262710+i),name='CLUSTER '+str(i),position=dict(lat=60.01+i*.0001,lon=24.01),stale=False,position_age_seconds=1) for i in range(10)]
     ]
     page.route('**/relative_map.js',lambda route:route.fulfill(path=Path('pmw/relative_map.js'),content_type='application/javascript'))
     page.route('**/wmm2025.js',lambda route:route.fulfill(path=os.environ['PMW_WMM'],content_type='application/javascript'))
     def health(route):
      if state['failed']:return route.fulfill(status=503,json={'error':'busy'})
      route.fulfill(json=dict(device_id='pluto',archive_id='test',archive=dict(latest=0,floor=0,used_bytes=0,quota_bytes=1000000),archive_stale=False,mode='local',radio='adapter_connected',ais='receiving',ais_requested=True,navigation='not_connected',navigation_fix=state['fix']))
     page.route('**/api/v1/health',health)
     page.route('**/api/v1/ais/targets',lambda route:route.fulfill(json=targets))
     page.goto(f'http://127.0.0.1:{server.server_port}')
     page.wait_for_function("document.querySelector('#nav').textContent.includes('Ручная точка') && document.querySelector('#mapSummary').textContent.includes('В радиусе')")
     assert page.locator('#plot').is_visible()
     assert 'Север сверху' in page.locator('#nav').inner_text()
     assert 'Без актуальных координат' in page.locator('#details').inner_text()
     assert 'NAME ONLY' in page.locator('#details').inner_text()
     assert 'Дальность' in page.locator('#details').inner_text()
     assert 'OLD · MMSI 123456703' in page.locator('#details').inner_text()
     # Draw with production function on visible canvas and check all label bounds.
     geometry=page.evaluate("""({fix,targets})=>{
       const a=PMWRelativeMap.draw(document.querySelector('#plot'),fix,targets,2,'auto',PMWWMM,new Date('2026-12-25'));
       return {count:a.points.length,labels:a.labels.length,collision:a.labels.some((x,i)=>a.labels.some((y,j)=>j>i&&PMWRelativeMap.collide(x,y))||a.occupied.some(o=>PMWRelativeMap.collide(x,o)))};
     }""",dict(fix=manual,targets=targets))
     assert geometry['count']==13 and geometry['labels']>=2 and not geometry['collision']
     # Click exact plotted target in CSS-scaled canvas; true range/bearing shown.
     page.locator('#plot').scroll_into_view_if_needed()
     xy=page.evaluate("({fix,targets})=>{const p=PMWRelativeMap.mapPoints(fix,targets,2,0)[0],b=document.querySelector('#plot').getBoundingClientRect(),side=Math.min(b.width,b.height);return [b.left+(b.width-side)/2+p.x*side/480,b.top+(b.height-side)/2+p.y*side/480]}",dict(fix=manual,targets=targets))
     page.mouse.click(*xy)
     assert 'дальность' in page.locator('#mapSelection').inner_text() and '0.0°' in page.locator('#mapSelection').inner_text()
     page.evaluate('statusRefresh()')
     assert 'NORTH' in page.locator('#mapSelection').inner_text()

     # Real viewport screenshot of actual map UI.
     page.locator('[data-widget=map]').scroll_into_view_if_needed()
     page.locator('[data-widget=map]').screenshot(path=f'../map-{width}.png')
     assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
     live=dict(manual,source='nmea',position_fresh=True,heading_fresh=True,magnetic_heading=355,cog_fresh=True,sog_fresh=True,cog=90,sog=4)
     state['fix']=live
     page.evaluate('statusRefresh()')
     page.wait_for_function("document.querySelector('#nav').textContent.includes('истинный курс')")
     assert page.evaluate("Number.isFinite(PMWWMM.declination(60,24,new Date('2026-12-25')))")
     page.locator('#orientation').select_option('north')
     assert 'Север сверху' in page.locator('#nav').inner_text()
     page.locator('#orientation').select_option('auto')
     state['fix']=dict(live,heading_fresh=False,sog=3)
     page.evaluate('statusRefresh()');page.wait_for_function("document.querySelector('#nav').textContent.includes('Север сверху')")
     state['fix']=dict(live,heading_fresh=False,sog=3.01)
     page.evaluate('statusRefresh()');page.wait_for_function("document.querySelector('#nav').textContent.includes('COG 90.0')")
     state['fix']=dict(live,position_fresh=False)
     page.evaluate('statusRefresh()');page.wait_for_function("document.querySelector('#nav').textContent.includes('Нет действительных')")
     assert not page.locator('#plot').is_visible()
     state['fix']=manual;page.evaluate('statusRefresh()');page.wait_for_function("document.querySelector('#nav').textContent.includes('Ручная точка')")
     state['failed']=True;page.evaluate('statusRefresh()');page.wait_for_function("document.querySelector('#nav').textContent.includes('Нет действительных')")
     assert not page.locator('#plot').is_visible()
     assert count['api/v1/navigation']==count['api/v1/simulation']==0
     print(width,'manual, WMM heading, north, strict 3kn COG, stale/failure hide, geometry and dense labels PASS',geometry,flush=True)
     page.close()
    browser.close()
   server.shutdown()
if __name__=='__main__':main()
