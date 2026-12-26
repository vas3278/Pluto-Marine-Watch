"""Actual embedded admin and receiver HTTP, synthetic AIS payloads/NMEA input only."""
import os,tempfile,threading,time
from pathlib import Path
from playwright.sync_api import sync_playwright
from pmw.admin_service import Admin,handler as admin_handler
from pmw.http_admission import BoundedHTTPServer
from pmw.manual_navigation import ManualNavigation
from pmw.receiver_http import handler
from pmw.receiver_log import ReceiverLog
from pmw.nmea import Receiver
from pmw.ais_targets import AISTargetStore
from test_ais_targets import frame

def sentence(body):
 c=0
 for ch in body:c^=ord(ch)
 return "$"+body+"*%02X"%c

def rmc(speed):
 return sentence(f"GPRMC,000000,A,6000.000,N,02900.000,E,{speed},270.0,251226,,,A")

def main():
 with tempfile.TemporaryDirectory() as d:
  p=Path(d)/'fix.json';store=ManualNavigation(p);reader=ManualNavigation(p);nmea=Receiver('udp://127.0.0.1:10110')
  def forbidden(*args):raise AssertionError('manual coordinate change invoked receiver controller')
  admin=Admin(run=forbidden,health=forbidden,recovery_path=None,manual_navigation=store)
  admin.sample=dict(process_state='running',receiver={'radio':'adapter_connected'},system={});admin.sample_at=time.monotonic()
  log=ReceiverLog(Path(d)/'archive',16000000);ais=AISTargetStore()
  for m,lat,lon in [(111111111,60.010,29.000),(222222222,60.0102,29.0002),(333333333,60.0,29.015),(444444444,60.019,29.0)]:
   assert ais.accept(frame(168,1,m,fields=[(61,28,round(lon*600000)),(89,27,round(lat*600000))]),168,161975000)
  assert ais.accept(frame(168,1,555555555,fields=[(61,28,108600000),(89,27,54600000)]),168,162025000)
  s=BoundedHTTPServer(('127.0.0.1',0),handler(log,status_provider=lambda:dict(radio='adapter_connected',ais_requested=True),ais_provider=ais,manual_navigation=reader,navigation_provider=nmea.navigation_fix),quiet_requests=True)
  a=BoundedHTTPServer(('127.0.0.1',0),admin_handler(admin),quiet_requests=True)
  threads=[threading.Thread(target=x.serve_forever) for x in (s,a)]
  for t in threads:t.start()
  try:
   with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=os.environ['PMW_CHROMIUM'],args=['--no-sandbox','--disable-dev-shm-usage'])
    for width in (1280,360):
     store.write(None);nmea.fields.clear();admin.sample_at=time.monotonic()
     ui=b.new_page(viewport=dict(width=width,height=900));adm=b.new_page(viewport=dict(width=width,height=900))
     errors=[];ui.on('pageerror',lambda e:errors.append(str(e)));adm.on('pageerror',lambda e:errors.append(str(e)))
     ui.goto(f'http://127.0.0.1:{s.server_port}/');adm.goto(f'http://127.0.0.1:{a.server_port}/')
     ui.wait_for_function("document.querySelector('#nav').textContent.includes('Нет действительных')")
     adm.locator('#navLat').fill('60');adm.locator('#navLon').fill('29');adm.locator('#navSave').click()
     adm.wait_for_function("document.querySelector('#navSaved').textContent.includes('Сохранённая')")
     ui.wait_for_function("document.querySelector('#nav').textContent.includes('Ручная точка') && document.querySelector('#mapSummary').textContent.includes('4')")
     assert 'Север сверху' in ui.locator('#nav').text_content()
     assert '555555555' in ui.locator('#details').text_content()
     assert ui.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
     ui.locator('[data-widget=map]').screenshot(path=f'{os.environ["PMW_NAV_EVIDENCE"]}/manual-map-{width}.png')
     # The entire range set and the dynamic range are rendered through HTTP.
     assert ui.locator('#range option').evaluate_all("o=>o.map(x=>x.value)")==['auto','0.5','1','2','5','10','20']
     ui.locator('#range').select_option('0.5')
     ui.wait_for_function("document.querySelector('#mapSummary').textContent.includes('0.5 NM')")
     ui.locator('#range').select_option('20')
     ui.wait_for_function("document.querySelector('#mapSummary').textContent.includes('20 NM')")
     ui.locator('#range').select_option('auto')
     ui.wait_for_function("document.querySelector('#mapSummary').textContent.includes('Авто') && document.querySelector('#mapSummary').textContent.includes('2 NM')")
     far=frame(168,1,666666666,fields=[(61,28,29*600000),(89,27,round(60.17*600000))])
     assert ais.accept(far,168,161975000)
     ui.wait_for_function("document.querySelector('#mapSummary').textContent.includes('Авто') && document.querySelector('#mapSummary').textContent.includes('20 NM')")
     ui.locator('[data-widget=map]').screenshot(path=f'{os.environ["PMW_NAV_EVIDENCE"]}/auto-map-{width}.png')
     with ais.lock:ais._targets.pop('666666666',None)
     ui.wait_for_function("document.querySelector('#mapSummary').textContent.includes('Авто') && document.querySelector('#mapSummary').textContent.includes('2 NM')")
     ui.locator('#range').select_option('2')

     nmea.feed(sentence('HCHDM,350.0,M'))
     ui.wait_for_function("document.querySelector('#nav').textContent.includes('истинный курс')")
     # Expected model from the same independently validated official JS, browser date.
     expected=ui.evaluate("((350+PMWWMM.declination(60,29,new Date()))%360+360)%360")
     assert f'{expected:.1f}°' in ui.locator('#nav').text_content()
     nmea.feed(rmc(3.1))
     with nmea.lock:
      val,_=nmea.fields['magnetic_heading'];nmea.fields['magnetic_heading']=(val,time.monotonic()-30)
     ui.wait_for_function("document.querySelector('#nav').textContent.includes('COG 270.0')")
     ui.locator('#orientation').select_option('north')
     assert 'Север сверху' in ui.locator('#nav').text_content()
     ui.locator('#orientation').select_option('auto')
     nmea.feed(rmc(3.0))
     ui.wait_for_function("document.querySelector('#nav').textContent.includes('Север сверху')")
     # Expired GPS -> fallback manual; COG no longer eligible with fixed reference.
     nmea.feed(rmc(5.0))
     with nmea.lock:
      val,_=nmea.fields['position'];nmea.fields['position']=(val,time.monotonic()-30)
     ui.wait_for_function("document.querySelector('#nav').textContent.includes('Ручная точка') && document.querySelector('#nav').textContent.includes('Север сверху')")
     admin.sample_at=time.monotonic();adm.locator('#navClear').click()
     ui.wait_for_function("document.querySelector('#nav').textContent.includes('Нет действительных')")
     assert not errors,errors
     ui.close();adm.close()
     print(width,'PASS actual admin→RAM→HTTP→map, manual north, magnetic WMM, fresh COG >3, explicit N, 3kn/stale fallback, 0.5–20 NM auto range and clear',flush=True)
    b.close()
  finally:
   for x in (s,a):x.shutdown();x.server_close()
   for t in threads:t.join()
if __name__=='__main__':main()
