"""Optional actual-browser regression; PMW_CHROMIUM points to Chromium."""
import os
from pathlib import Path
import tempfile
import threading
from urllib.request import urlopen
import json
from playwright.sync_api import sync_playwright
from pmw.receiver_log import ReceiverLog
from pmw.receiver_service import ReceiverService
from pmw.plan_builder import build,factory_request
from pmw.receiver_http import handler
from pmw.http_admission import BoundedHTTPServer

def main():
    req=factory_request(standard_capacity=30)
    cfg=build(req,allow_extended_tuning=True,standard_capacity=30)
    voice=[r["frequency_hz"] for r in cfg["routes"] if r["kind"]=="voice"]
    digital=[r["frequency_hz"] for r in cfg["routes"] if r["kind"]=="digital"]
    floor=27570044851
    with tempfile.TemporaryDirectory() as d:
        log=ReceiverLog(Path(d)/"ring",100000)
        svc=ReceiverService(log,req,standard_capacity=30,bench_calibration={"plan_id":cfg["plan_id"],"quiet_power_sum":{str(f):floor for f in voice}})
        svc.state="adapter_connected"
        for i in range(len(cfg["routes"])):svc.ingest_metric(i,499*256,floor,2048000,17)
        calls=[];reject=[False]
        def sql(change=None):
            if change is not None:
                calls.append(change)
                if reject[0]:
                    reject[0]=False
                    raise ValueError("injected rejected SQL write")
            return svc.squelch_settings(change)
        with BoundedHTTPServer(("127.0.0.1",0),handler(log,receiver_config=cfg,metric_provider=svc.metric_snapshot,squelch_provider=sql,live=svc.live,status_provider=svc.snapshot),quiet_requests=True) as http:
            threading.Thread(target=http.serve_forever,daemon=True).start()
            url=f"http://127.0.0.1:{http.server_port}"
            def actual():return json.load(urlopen(url+"/api/v1/squelch",timeout=3))
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=os.environ["PMW_CHROMIUM"],args=["--no-sandbox","--disable-dev-shm-usage"])
                    for width in (1280,360):
                        svc.squelch_settings({"global":3})
                        svc.squelch_settings({"frequency_hz":voice[0],"override":None})
                        calls.clear()
                        page=browser.new_page(viewport={"width":width,"height":900})
                        errors=[];page.on("pageerror",lambda e: errors.append(str(e)))
                        page.goto(url)
                        page.wait_for_function("!document.querySelector('#sqlGlobal').disabled && document.querySelectorAll('.sqlChannelRange').length===24 && document.querySelector('#channelSummary').textContent.includes('0 с открытым SQL')")
                        assert not page.locator("#sqlVoice").count() and not page.locator("#sqlPanel").count()
                        assert page.locator(".channelRow.rxActive").count()==0
                        assert all(not page.locator(f".channelRow[data-frequency='{f}'] .sqlRow").count() for f in digital)
                        g=page.locator("#sqlGlobal")
                        first=page.locator(f"#sql-{voice[0]}")
                        second=page.locator(f"#sql-{voice[1]}")
                        card=first.locator("../..")
                        assert "SQL закрыт" in card.inner_text()
                        assert "Над фоном 0.0 dB" in card.inner_text()
                        assert "41." not in card.inner_text()
                        assert "сырое отношение мощностей 41." in (card.locator(".channelMain small").get_attribute("title") or "")
                        first.scroll_into_view_if_needed()
                        box=first.bounding_box()
                        page.evaluate("window.originalSlider=document.querySelector('#sql-"+str(voice[0])+"')")
                        page.mouse.move(box["x"]+box["width"]*.4,box["y"]+box["height"]/2);page.mouse.down()
                        page.mouse.move(box["x"]+box["width"]*.8,box["y"]+box["height"]/2)
                        page.wait_for_timeout(1750)
                        assert page.evaluate("window.originalSlider===document.querySelector('#sql-"+str(voice[0])+"')")
                        assert first.evaluate("el=>el===document.activeElement")
                        assert len(calls)==0,calls
                        page.mouse.up()
                        page.wait_for_function("document.querySelector('#sqlStatus').textContent==='SQL · голос'")
                        override=actual()["voice"][str(voice[0])]["override"]
                        assert override is not None and override>=5,override
                        assert len(calls)==1,calls
                        g.focus();g.press("Home")
                        for _ in range(5):g.press("ArrowRight")
                        page.wait_for_function("document.querySelector('#sqlStatus').textContent==='SQL · голос' && document.querySelector('#sqlGlobal').value==='5'")
                        assert actual()["global"]==5
                        assert int(first.input_value())==override
                        assert second.input_value()=="5"
                        card.get_by_role("button",name="Использовать общий SQL",exact=False).click()
                        page.wait_for_function("document.querySelector('#sqlStatus').textContent==='SQL · голос'")
                        assert actual()["voice"][str(voice[0])]["override"] is None
                        assert first.input_value()=="5"
                        reject[0]=True
                        first.focus();first.press("End")
                        page.wait_for_function("document.querySelector('#sqlStatus').textContent.includes('SQL не подтверждён; показаны фактические уровни')")
                        assert first.input_value()=="5" and actual()["voice"][str(voice[0])]["override"] is None
                        g.focus();g.press("ArrowRight");g.press("ArrowLeft")
                        page.wait_for_function("document.querySelector('#sqlStatus').textContent==='SQL · голос'")
                        assert page.evaluate("""Array.from(document.querySelectorAll('.sqlRow')).every(r=>{const b=r.getBoundingClientRect();return Array.from(r.children).filter(c=>getComputedStyle(c).display!=='none').every(c=>{const x=c.getBoundingClientRect();return x.left>=b.left-1&&x.right<=b.right+1})})""")
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                        assert abs(g.bounding_box()["y"]-page.locator("#autoVolume").bounding_box()["y"])<5
                        assert not errors,errors
                        if os.environ.get("PMW_BROWSER_SCREENSHOTS"):
                            page.evaluate("document.activeElement.blur()")
                            page.locator("#channelList").evaluate("el=>el.parentElement.scrollTop=0")
                            page.evaluate("scrollTo(0,0)")
                            page.screenshot(path=str(Path(os.environ["PMW_BROWSER_SCREENSHOTS"])/f"recovered-ui-{width}.png"),full_page=True)
                        page.close()
                        print(width,"PASS: effective quiet, raw diagnostic only, keyed slider drag, one POST, keyboard global, inheritance/reset, rejected write reconciles, no digital slider, no overlap")
                    svc.bench_gate=None
                    page=browser.new_page();page.goto(url)
                    page.wait_for_function("document.querySelector('#sqlStatus').textContent.includes('нужна калибровка') && document.querySelectorAll('.sqlChannelRange').length===24")
                    assert page.locator("#sqlGlobal").is_disabled()
                    assert page.locator(".sqlChannelRange:disabled").count()==24
                    page.close();browser.close()
                    print("Uncalibrated controls disabled PASS")
            finally:http.shutdown()

if __name__=="__main__":main()
