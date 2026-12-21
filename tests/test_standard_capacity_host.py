import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from pmw.plan_builder import factory_request
from pmw.receiver_http import handler
from pmw.receiver_log import ReceiverLog
from pmw.receiver_service import ReceiverService
from pmw.route_control import payload, verify_device_capacity


class StandardCapacityHostTest(unittest.TestCase):
    def test_device_capacity(self):
        with tempfile.TemporaryDirectory() as work:
            control=Path(work)/"routes"
            verify_device_capacity(control,36)
            with self.assertRaises(ValueError):
                verify_device_capacity(control,30)
            for value,expected,passes in [("30\n",30,True),("36\n",36,True),("36\n",30,False),
                                          ("30\n",36,False),("x",36,False),("030\n",30,False)]:
                control.with_name("route_capacity").write_text(value)
                if passes:
                    verify_device_capacity(control,expected)
                else:
                    with self.assertRaises(ValueError):
                        verify_device_capacity(control,expected)

    def test_web_and_routes(self):
        with tempfile.TemporaryDirectory() as work:
            log=ReceiverLog(Path(work)/"receiver.sqlite",2000)
            for profile,capacity,catalog_limit,count in [("standard",30,30,30),("standard",36,36,36),
                                                         ("compact",36,36,93)]:
                service=ReceiverService(log,factory_request(profile,standard_capacity=capacity),profile=profile,
                                        standard_capacity=capacity)
                if profile=="standard":
                    self.assertEqual(len(payload(service.config).split()),count)
                with ThreadingHTTPServer(("127.0.0.1",0),handler(log,receiver_config=service.config)) as server:
                    thread=threading.Thread(target=server.serve_forever)
                    thread.start()
                    try:
                        base=f"http://127.0.0.1:{server.server_port}/api/v1"
                        def get(path):
                            with urlopen(base+path,timeout=3) as reply:
                                return json.load(reply)
                        current=get("/plans/current")
                        catalog=get("/plans/catalog")
                        self.assertEqual(len(current["configured_routes"]),count)
                        self.assertEqual(current["channel_limit"],capacity if profile=="standard" else None)
                        self.assertEqual(get("/channels")["channel_limit"],current["channel_limit"])
                        self.assertEqual(catalog["standard_limit"],catalog_limit)
                        self.assertEqual(len(catalog["channels"]),93)
                        self.assertEqual(sum(c["factory_priority"] is not None for c in catalog["channels"]),catalog_limit)
                        def preview(size):
                            req=Request(base+"/plans/validate",data=json.dumps(dict(grids=[
                                dict(start_hz=433000000,step_hz=25000,count=size)])).encode(),
                                headers={"Content-Type":"application/json"})
                            with urlopen(req,timeout=3) as reply:
                                return json.load(reply)
                        self.assertEqual(preview(catalog_limit)["preview"]["hardware_channels"],catalog_limit)
                        with self.assertRaises(HTTPError) as err:
                            preview(catalog_limit+1)
                        self.assertEqual(err.exception.code,400)
                        err.exception.close()
                    finally:
                        server.shutdown()
                        thread.join()
