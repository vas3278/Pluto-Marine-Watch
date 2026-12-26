"""Actual HTTP/admin click and boot-scoped journal time in Chromium."""
import os,tempfile,threading,time
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright
from pmw.admin_service import Admin,handler as admin_handler
from pmw.receiver_http import handler
from pmw.http_admission import BoundedHTTPServer
from pmw.receiver_log import ReceiverLog
from pmw.ais_targets import AISTargetStore
from pmw.time_sync import TimeSync, anchor_read
from pmw.recording_clock import clock_sample
from test_time_sync import GOOD,BAD,OLD,UTC
from test_ais_rx_native import crc_x25
from test_ais_targets import frame

def main():
 with tempfile.TemporaryDirectory() as d:
  path=Path(d)/'clock.json'; clock=TimeSync(path);store=AISTargetStore()
  admin=Admin(run=lambda *a: (_ for _ in ()).throw(AssertionError('controller called')),health=lambda:None,recovery_path=None,time_sync=clock)
  admin.sample={'process_state':'running','receiver':{'radio':'adapter_connected','ais_requested':True},'system':{}}
  log=ReceiverLog(Path(d)/'archive',16000000)
  a=BoundedHTTPServer(('127.0.0.1',0),admin_handler(admin),quiet_requests=True)
  r=BoundedHTTPServer(('127.0.0.1',0),handler(log,ais_provider=store),quiet_requests=True)
  threads=[threading.Thread(target=x.serve_forever) for x in (a,r)]
  for t in threads:t.start()
  try:
   with patch('pmw.time_sync.anchor_read',lambda ref=None: anchor_read(path,ref)), sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=os.environ['PMW_CHROMIUM'],args=['--no-sandbox','--disable-dev-shm-usage'])
    for width in (1280,360):
     admin.sample_at=time.monotonic(); adm=b.new_page(viewport={'width':width,'height':1000},timezone_id='Europe/Moscow')
     errors=[];adm.on('pageerror',lambda e: errors.append(str(e)))
     adm.goto(f'http://127.0.0.1:{a.server_port}/')
     adm.locator('#time_sync_ais').click()
     adm.wait_for_function("document.querySelector('#time_sync_cancel').disabled===false")
     # Invalid synthetic packet ignored, synthetic type 11 sets anchor.
     time.sleep(.02)
     for x in (BAD,GOOD):
      payload=bytes.fromhex(x);assert crc_x25(payload[:-2])==int.from_bytes(payload[-2:],'little')
      store.accept(payload[:-2],168,161975000)
     clock.observe(store.health())
     adm.wait_for_function("document.querySelector('#timeSource').textContent.includes('123456789') && !document.querySelector('#timeSource').textContent.includes('Ожидание нового AIS')",timeout=10000)
     assert 'предварительно' in adm.locator('#timeSource').text_content()
     assert clock.snapshot()['anchor']['monotonic_ms']>clock.armed
     assert '23.12.2026' in adm.locator('#timeState').text_content()
     assert adm.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
     adm.locator('#timeState').scroll_into_view_if_needed()
     adm.locator('.card').filter(has=adm.locator('#timeState')).screenshot(path=f'{os.environ["PMW_TIME_EVIDENCE"]}/time-{width}.png')
     ui=b.new_page(timezone_id='Europe/Moscow')
     ui.goto(f'http://127.0.0.1:{r.server_port}/')
     ui.wait_for_function("typeof PMWRecordingClock === 'object'")
     ref=clock_sample(); anchor=clock.snapshot()['anchor']
     result=ui.evaluate("""async r=>{await PMWRecordingClock.refresh();return PMWRecordingClock.format(r)}""",dict(recording_clock='approximate_ingest',clock_boot_id=ref['clock_boot_id'],recording_monotonic_ms=anchor['monotonic_ms']))
     assert '23:07:34' in result and 'AIS предварительно' in result,result
     adm.locator('#time_sync_cancel').click();adm.wait_for_function("document.querySelector('#time_sync_cancel').disabled===true")
     adm.locator('#time_sync_reset').click();adm.wait_for_function("document.querySelector('#timeState').textContent.includes('Часы браузера')")
     assert not path.exists()
     assert not errors,errors
     adm.close();ui.close(); print(width,'PASS admin button → synthetic CRC frame → RAM anchor → receiver clock → local archive',flush=True)
    b.close()
  finally:
   for x in (a,r):x.shutdown();x.server_close()
   for t in threads:t.join()
if __name__=='__main__':main()
