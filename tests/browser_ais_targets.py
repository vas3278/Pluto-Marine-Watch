"""Actual receive-only browser fixture. Run with PMW_CHROMIUM=/path/to/chromium."""
import os,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
from pmw.ais_targets import AISTargetStore
from pmw.receiver_log import ReceiverLog
from pmw.receiver_http import handler
from pmw.http_admission import BoundedHTTPServer
from test_ais_targets import frame,text_fields

def main():
    with tempfile.TemporaryDirectory() as d:
        store=AISTargetStore()
        log=ReceiverLog(Path(d)/"ring",100000)
        with BoundedHTTPServer(("127.0.0.1",0),handler(log,ais_provider=store),quiet_requests=True) as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            url=f"http://127.0.0.1:{server.server_port}"
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=os.environ["PMW_CHROMIUM"],args=["--no-sandbox","--disable-dev-shm-usage"])
                    for width in (1280,360):
                        page=browser.new_page(viewport={"width":width,"height":900})
                        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                        page.goto(url)
                        if width==1280:
                            page.wait_for_function("document.querySelector('#details').textContent.includes('Нет подтверждённых целей')")
                            store.accept(frame(168,1,fields=[(61,28,18000000),(89,27,36000000)]),168,161975000)
                            store.accept(frame(160,24,fields=text_fields(40,"TEST VESSEL",20)),160,162025000)
                        page.wait_for_function("document.querySelector('#details').textContent.includes('TEST VESSEL')")
                        t=page.locator("#details").inner_text()
                        assert "60.00000, 30.00000" in t and "123456700" in t and "UTC" in t
                        assert "Навигационные данные отсутствуют" in page.locator("#nav").inner_text()
                        assert page.locator("#plot").evaluate("(e)=>getComputedStyle(e).display")=="none"
                        assert "CPA" not in t and "Дальность" not in t
                        assert page.locator("#details").evaluate("(e)=>e.scrollWidth<=e.clientWidth+1")
                        assert not errors,errors
                        page.close()
                        print("AIS Chromium",width,"PASS")
                    browser.close()
            finally:server.shutdown()

if __name__=="__main__":main()
