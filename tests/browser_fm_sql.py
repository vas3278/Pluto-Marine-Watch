"""Actual embedded browser/API test of continuous SQL, no physical board actions."""
import os,tempfile,threading,time
from pathlib import Path
from playwright.sync_api import sync_playwright
from pmw.admin_service import Admin,handler as admin_handler
from pmw.http_admission import BoundedHTTPServer
from pmw.receiver_http import handler
from pmw.receiver_log import ReceiverLog
from pmw.receiver_service import ReceiverService
from pmw.plan_builder import factory_request
from test_fm_squelch import tone

with tempfile.TemporaryDirectory() as d:
    log=ReceiverLog(Path(d)/"ring",16000000);svc=ReceiverService(log,factory_request(standard_capacity=30),
        standard_capacity=30,fm_squelch=True,fm_sql_library=os.environ["PMW_TEST_FM_SQL_LIB"])
    svc.state="adapter_connected";freq,ch=next(iter(svc.bench_gate.voice.items()))
    for i in range(40):
        for c in svc.bench_gate.voice.values():
            svc.ingest_metric(c,(499+500*i)*256,1000,100,16)
            svc.ingest_pcm(c,i*160,tone(.01,freq=1000 if c==ch else 4500,amp=12000,noise=100),True)
    h=lambda:dict(svc.snapshot(),squelch=svc.bench_gate.health_summary())
    a=Admin(lambda _: (_ for _ in ()).throw(AssertionError("unexpected physical controller")),h,
            recovery_path=None,stop_intent=lambda:False,fm_sql=True)
    s=BoundedHTTPServer(("127.0.0.1",0),handler(log,receiver_config=svc.config,metric_provider=svc.metric_snapshot,
        squelch_provider=svc.squelch_settings,live=svc.live,status_provider=svc.snapshot),quiet_requests=True)
    adm=BoundedHTTPServer(("127.0.0.1",0),admin_handler(a),quiet_requests=True)
    threads=[threading.Thread(target=x.serve_forever) for x in (s,adm)]
    for t in threads:t.start()
    try:
        with sync_playwright() as pw:
            b=pw.chromium.launch(executable_path=os.environ.get("PMW_CHROMIUM","/usr/bin/chromium"),args=["--no-sandbox","--disable-dev-shm-usage"])
            for width in (1280,360):
                svc.squelch_settings({"global":3});svc.squelch_settings({"frequency_hz":freq,"override":None})
                a.sample={"process_state":"running","receiver":h(),"system":{}};a.sample_at=time.monotonic()
                page=b.new_page(viewport={"width":width,"height":900})
                admin=b.new_page(viewport={"width":width,"height":900})
                errors=[]
                for p in (page,admin):p.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{s.server_port}/");admin.goto(f"http://127.0.0.1:{adm.server_port}/")
                page.wait_for_function("document.querySelector('#sqlStatus').textContent==='SQL · ЧМ-несущая' && document.querySelectorAll('.sqlChannelRange').length===24")
                assert not page.locator("#sqlGlobal").is_disabled()
                assert page.locator(".channelRow.rxActive").count()==1
                assert "Шум" in page.locator(f".channelRow[data-frequency='{freq}']").inner_text()
                slide=page.locator(f"#sql-{freq}")
                slide.focus();slide.press("End")
                page.wait_for_function("document.querySelector('#sqlStatus').textContent==='SQL · ЧМ-несущая'")
                assert svc.squelch_settings()["voice"][str(freq)]["override"]==9
                admin.wait_for_function("!document.querySelector('#restart_fm_ais').disabled")
                assert admin.locator("#calibrate").is_hidden() and admin.locator("#quiet").is_hidden()
                assert admin.locator("#fmSqlInfo").is_visible()
                assert "открыто 1 / 24" in admin.locator("#floors").inner_text()
                assert admin.locator("#restart_fm").is_disabled()
                for p in (page,admin):assert p.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                if os.environ.get("PMW_BROWSER_SCREENSHOTS"):
                    page.screenshot(path=str(Path(os.environ["PMW_BROWSER_SCREENSHOTS"])/f"fm-ui-{width}.png"))
                    admin.locator("#fmSqlInfo").scroll_into_view_if_needed()
                    admin.screenshot(path=str(Path(os.environ["PMW_BROWSER_SCREENSHOTS"])/f"fm-admin-{width}.png"))
                assert not errors,errors
                page.close();admin.close()
                print(width,"PASS FM SQL sliders, one detected carrier, no calibration controls, independent AIS")
            b.close()
    finally:
        for x in (s,adm):x.shutdown();x.server_close()
        for t in threads:t.join()
