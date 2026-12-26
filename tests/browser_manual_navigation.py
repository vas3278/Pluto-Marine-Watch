"""Actual Chromium/admin HTTP regression. Pass chromium executable as argv1."""
import sys,tempfile,threading,time
from pathlib import Path
from playwright.sync_api import sync_playwright
from pmw.admin_service import Admin,handler
from pmw.http_admission import BoundedHTTPServer
from pmw.manual_navigation import ManualNavigation

with tempfile.TemporaryDirectory() as d:
    store=ManualNavigation(Path(d)/"manual-navigation.json")
    def forbidden(*args):raise AssertionError("manual coordinates invoked controller")
    admin=Admin(run=forbidden,health=forbidden,recovery_path=None,manual_navigation=store)
    admin.sample=dict(process_state="running",receiver={"radio":"adapter_connected"},system={})
    admin.sample_at=time.monotonic()
    srv=BoundedHTTPServer(("127.0.0.1",0),handler(admin),quiet_requests=True)
    t=threading.Thread(target=srv.serve_forever);t.start()
    try:
        with sync_playwright() as p:
            b=p.chromium.launch(executable_path=sys.argv[1],args=["--no-sandbox"])
            for width in (1280,360):
                admin.sample_at=time.monotonic()
                page=b.new_page(viewport={"width":width,"height":800})
                errs=[];page.on("pageerror",lambda e:errs.append(str(e)))
                page.goto(f"http://127.0.0.1:{srv.server_port}/")
                page.wait_for_function("document.querySelector('#navSaved').textContent.includes('не задана')")
                page.locator("#navLat").fill("91");page.locator("#navLon").fill("0")
                assert not page.locator("#navSave").is_enabled()
                page.locator("#navLat").fill("0");page.locator("#navLon").fill("-179.1234")
                page.wait_for_timeout(4100)
                assert page.locator("#navLat").input_value()=="0"
                assert page.locator("#navLon").input_value()=="-179.1234"
                assert page.locator("#navSave").is_enabled()
                page.locator("#navSave").click()
                page.wait_for_function("document.querySelector('#navSaved').textContent.includes('-179.1234')")
                assert store.snapshot()["position"]=={"lat":0.0,"lon":-179.1234}
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.locator("#navClear").click()
                page.wait_for_function("document.querySelector('#navSaved').textContent.includes('не задана')")
                assert not store.snapshot()["valid"]
                assert not errs,errs
                print(width,"PASS save zero/negative, invalid disabled, unsaved across polling, clear, no overflow/errors")
                page.close()
            b.close()
    finally:srv.shutdown();t.join();srv.server_close()
