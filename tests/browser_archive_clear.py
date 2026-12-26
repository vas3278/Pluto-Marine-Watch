"""Actual independent admin HTML confirmation, no hardware/RF or live archive."""
import os,threading,time
from unittest.mock import patch
from playwright.sync_api import sync_playwright
from pmw.admin_service import Admin,handler
from pmw.http_admission import BoundedHTTPServer

calls=[]
live_calls=[]
current_health=None
def run(action):
    assert action=="status"
    return 0,"PMW bench is stopped."
a=Admin(run,lambda:current_health,recovery_path=None,stop_intent=lambda:False)
a.capture_status=lambda:{"state":"complete","channels":[]}
def state(name):
    global current_health
    current_health={"archive_clear_capable":True,"boot_id":"test-session","archive_id":"old"} if name=="live" else None
    with a.lock:
        a.sample={"process_state":"running" if name=="live" else name,"receiver":current_health,"capture":{"state":"complete","channels":[]}}
        a.sample_at=time.monotonic()
server=BoundedHTTPServer(("127.0.0.1",0),handler(a),quiet_requests=True)
thread=threading.Thread(target=server.serve_forever);thread.start()
base=f"http://127.0.0.1:{server.server_port}"
try:
    with patch("pmw.admin_service.clear_stopped_archive",lambda:calls.append(1) or dict(already_empty=False,cleared_records=42,checkpoint=True)), patch("pmw.admin_service.request_live_clear",lambda boot:live_calls.append(boot) or dict(state="cleared",cleared_records=42)):
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("PMW_CHROMIUM","/usr/bin/chromium"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
            for width in (1280,360):
                page=browser.new_page(viewport={"width":width,"height":800});errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                state("running");page.goto(base)
                page.wait_for_timeout(300)
                assert page.locator("#archive_clear").is_disabled()
                state("unknown");page.evaluate("refresh()");page.wait_for_timeout(200)
                assert page.locator("#archive_clear").is_disabled()
                state("stopped");page.evaluate("refresh()");page.wait_for_timeout(200)
                assert page.locator("#archive_clear").is_enabled()
                before=len(calls)
                page.once("dialog",lambda d:d.dismiss());page.locator("#archive_clear").click()
                page.wait_for_timeout(150);assert len(calls)==before
                page.once("dialog",lambda d:d.accept());page.locator("#archive_clear").click()
                for _ in range(30):
                    if len(calls)>before:break
                    page.wait_for_timeout(100)
                assert len(calls)==before+1
                state("live");page.evaluate("refresh()")
                page.wait_for_function("!document.querySelector('#archive_clear').disabled")
                live_before=len(live_calls)
                page.once("dialog",lambda d:d.dismiss());page.locator("#archive_clear").click()
                page.wait_for_timeout(150);assert len(live_calls)==live_before
                page.once("dialog",lambda d:d.accept());page.locator("#archive_clear").click()
                for _ in range(30):
                    if len(live_calls)>live_before:break
                    page.wait_for_timeout(100)
                assert len(live_calls)==live_before+1 and len(calls)==before+1
                assert not errors,errors
                assert page.locator("#capture_clear").is_visible()
                assert page.locator("#archive_clear").is_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                page.close()
                print(f"PASS {width}px: unsupported running/unknown disabled, supported live enabled, cancel no request, confirm one request, IQ control separate")
            browser.close()
finally:server.shutdown();thread.join();server.server_close()
