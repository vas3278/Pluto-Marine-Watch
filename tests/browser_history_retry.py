import tempfile,threading,os
from pathlib import Path
from playwright.sync_api import sync_playwright
from pmw.audio_events import AudioEvents
from pmw.recording_clock import clock_sample
from pmw.receiver_log import ReceiverLog
from pmw.receiver_http import handler
from pmw.http_admission import BoundedHTTPServer

def main():
 with tempfile.TemporaryDirectory() as d:
  log=ReceiverLog(Path(d)/'ring',1000000)
  for boot,enabled in [('old-service',False),('new-service',True)]:
   audio=AudioEvents(log,'pluto',boot,{0:156800000},preroll_samples=0)
   audio.recording_clock_enabled=enabled
   audio.ingest(0,0,bytes(3200),True);audio.close()
  assert clock_sample()
  with BoundedHTTPServer(('127.0.0.1',0),handler(log),quiet_requests=True) as http:
   threading.Thread(target=http.serve_forever,daemon=True).start()
   url=f'http://127.0.0.1:{http.server_port}'
   try:
    with sync_playwright() as pw:
     browser=pw.chromium.launch(executable_path=os.environ.get('PMW_CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox','--disable-dev-shm-usage'])
     for width in (1280,360):
      page=browser.new_page(viewport={'width':width,'height':900},timezone_id='Europe/Helsinki')
      page.goto(url)
      page.wait_for_function("document.querySelector('#pmwEvents').textContent.includes('время браузера') && document.querySelector('#pmwEvents').textContent.includes('Время записи неизвестно')")
      attempts=[]
      def one_busy(route):
       if 'direction=current' in route.request.url:
        attempts.append(route.request.url)
        if len(attempts)==1:return route.fulfill(status=503,json={'error':'receiver_busy'})
       route.continue_()
      page.route('**/api/v1/desktop/history?*',one_busy)
      page.locator('#pmwEvents button').first.click()
      page.wait_for_function("document.querySelector('#historyMessage').textContent.includes('время браузера')");assert len(attempts)==2
      # Boot mismatch and old UTC are never promoted to trusted known time.
      assert page.evaluate("PMWRecordingClock.format({clock_boot_id:'a'.repeat(32),recording_clock:'approximate_ingest',recording_monotonic_ms:0})")=='Время записи неизвестно'
      assert page.evaluate("PMWRecordingClock.format({start_utc:'1970-01-01T00:00:00Z'})")=='Время записи неизвестно'
      assert '02:00:00' in page.evaluate("PMWRecordingClock.format({start_utc:'2026-01-01T00:00:00Z',clock_synchronized:true})")
      page.goto(url+'/classic')
      page.wait_for_function("document.querySelector('#events').textContent.includes('время браузера') && document.querySelector('#events').textContent.includes('Время записи неизвестно')")
      print(width,'journal / channel history / classic / unknown and timezone PASS')
      page.close()
     browser.close()
   finally:http.shutdown()
if __name__=='__main__':main()
