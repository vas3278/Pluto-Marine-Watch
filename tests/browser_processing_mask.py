"""Real channel-card interaction against the same page-boundary control API."""
import os,tempfile,threading,time
from pathlib import Path
from playwright.sync_api import sync_playwright
from pmw.http_admission import BoundedHTTPServer
from pmw.receiver_http import handler
from pmw.receiver_log import ReceiverLog
from pmw.receiver_service import ReceiverService
from pmw.plan_builder import factory_request

with tempfile.TemporaryDirectory() as d:
    log=ReceiverLog(Path(d)/"ring",16000000);svc=ReceiverService(log,factory_request(standard_capacity=30),standard_capacity=30)
    svc.state="adapter_connected";svc.dma_backend="native"
    f=svc.audio.frequencies[next(iter(svc.audio.frequencies))]
    digit=next(r["frequency_hz"] for r in svc.routes if r["kind"]=="digital")
    server=BoundedHTTPServer(("127.0.0.1",0),handler(log,receiver_config=svc.config,live=svc.live,
        status_provider=svc.snapshot,metric_provider=svc.metric_snapshot,processing_provider=svc.processing),quiet_requests=True)
    t=threading.Thread(target=server.serve_forever);t.start()
    done=threading.Event()
    def boundaries():
        while not done.wait(.01):svc._service_route_mask()
    bnd=threading.Thread(target=boundaries);bnd.start()
    try:
        with sync_playwright() as pw:
            b=pw.chromium.launch(executable_path=os.environ.get("PMW_CHROMIUM","/usr/bin/chromium"),args=["--no-sandbox","--disable-dev-shm-usage"])
            for width in (1280,360):
                p=b.new_page(viewport={"width":width,"height":900});errors=[]
                p.on("pageerror",lambda e:errors.append(str(e)))
                p.goto(f"http://127.0.0.1:{server.server_port}/")
                for freq in (f,digit):
                    row=p.locator(f".channelRow[data-frequency='{freq}']")
                    row.locator("button").filter(has_text="ARM ВЫКЛ").click()
                    row.locator("button").filter(has_text="ARM ВКЛ").wait_for()
                    assert freq in svc.processing()["disabled_hz"]
                    assert "ARM отключён" in row.locator(".channelMain small").inner_text()
                    if freq==f:assert row.locator("button").filter(has_text="▶").is_disabled()
                    row.locator("button").filter(has_text="ARM ВКЛ").click()
                    row.locator("button").filter(has_text="ARM ВЫКЛ").wait_for()
                    assert freq not in svc.processing()["disabled_hz"]
                assert p.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                assert not errors,errors;p.close()
                print(width,"PASS voice + digital route mask UI")
            b.close()
    finally:
        done.set();bnd.join();server.shutdown();server.server_close();t.join()
