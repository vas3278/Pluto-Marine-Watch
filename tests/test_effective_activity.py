import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import urlopen
from http.server import ThreadingHTTPServer

from pmw.receiver_log import ReceiverLog
from pmw.receiver_service import ReceiverService
from pmw.plan_builder import build,factory_request
from pmw.receiver_http import handler

class EffectiveActivity(unittest.TestCase):
    def test_raw_open_calibrated_closed_digital_and_history(self):
        req=factory_request(standard_capacity=30)
        cfg=build(req,allow_extended_tuning=True,standard_capacity=30)
        voices=[i for i,r in enumerate(cfg["routes"]) if r["kind"]=="voice"]
        digital=next(i for i,r in enumerate(cfg["routes"]) if r["kind"]=="digital")
        ch,unknown=voices[:2]
        f=cfg["routes"][ch]["frequency_hz"]
        floor=27_570_044_851
        with tempfile.TemporaryDirectory() as d:
            log=ReceiverLog(Path(d)/"ring",100000)
            base=dict(device_id="pluto",boot_id="old",frequency_hz=f,channel=16,event_id="old")
            log.append(dict(base,type="EVENT_START",sequence=0,monotonic_sample_index=0))
            log.append(dict(base,type="AUDIO",sequence=2,monotonic_sample_index=1,
                            codec="pcm_s16le",sample_rate_hz=16000,channels=1),b"\x00\x00")
            svc=ReceiverService(log,req,standard_capacity=30,
                bench_calibration={"plan_id":cfg["plan_id"],"quiet_power_sum":{str(f):floor}})
            svc.state="adapter_connected"
            svc.ingest_metric(ch,499*256,floor,2048000,17)
            svc.ingest_metric(unknown,499*256,floor,2048000,17)
            svc.ingest_metric(digital,499*256,floor,2048000,17)
            http=ThreadingHTTPServer(("127.0.0.1",0),handler(log,receiver_config=cfg,
                metric_provider=svc.metric_snapshot))
            t=threading.Thread(target=http.serve_forever);t.start()
            uri=f"http://127.0.0.1:{http.server_port}/api/v1/desktop"
            def get(path):
                with urlopen(uri+path,timeout=2) as r:return json.load(r)
            try:
                def activity():return {r["frequency_hz"]:r for r in get("/activity")}
                rows=activity()
                row=rows[f]
                self.assertEqual(row["state"],"recorded")
                self.assertIs(row["sql_open"],False)
                self.assertIs(row["raw_fpga_rx_active"],True)
                self.assertAlmostEqual(row["above_floor_db"],0)
                self.assertGreater(row["raw_fpga_snr_db"],40)
                self.assertIsNone(row["snr_db"])
                self.assertTrue(row["history_present"])
                self.assertEqual(get("/events")[0]["status"],"incomplete")
                row=rows[cfg["routes"][unknown]["frequency_hz"]]
                self.assertIs(row["sql_open"],True)
                self.assertEqual(row["sql_mode"],"uncalibrated_fail_open")
                row=rows[cfg["routes"][digital]["frequency_hz"]]
                self.assertIsNone(row["sql_open"])
                self.assertNotEqual(row["state"],"receiving")
                self.assertEqual(row["route_kind"],"digital")
                svc.ingest_metric(ch,999*256,floor*5,2048000,17)
                self.assertTrue(activity()[f]["sql_open"])
                for i in range(5):svc.ingest_metric(ch,(1499+500*i)*256,floor,2048000,17)
                self.assertFalse(activity()[f]["sql_open"])
                svc.state="adapter_error"
                self.assertIsNone(activity()[f]["sql_open"])
                self.assertEqual(activity()[f]["state"],"recorded")
            finally:http.shutdown();t.join();http.server_close()
