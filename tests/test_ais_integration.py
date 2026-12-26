"""Actual companion callback into bounded target state, no physical DMA or device."""
import os,unittest
from pmw.ais_rx_native import NativeAIS
from pmw.ais_targets import AISTargetStore
from test_ais_rx_native import generate,records,CFG
from test_ais_targets import frame

@unittest.skipUnless(os.getenv("PMW_TEST_AIS_LIB"),"set PMW_TEST_AIS_LIB")
class AISIntegration(unittest.TestCase):
    def test_native_callback_updates_target_after_crc(self):
        data=frame(168,1,fields=[(61,28,18000000),(89,27,36000000)])
        store=AISTargetStore(enabled=False)
        rx=NativeAIS(CFG,store,os.environ["PMW_TEST_AIS_LIB"])
        try:
            for page in records(generate(data,noise=60000)):
                rx.feed(page)
            self.assertIsNone(rx.error)
            self.assertEqual(store.health()["ais"],"receiving")
            self.assertEqual(store.targets()[0]["mmsi"],"123456700")
            self.assertEqual(store.targets()[0]["position"],{"lon":30.0,"lat":60.0})
            self.assertEqual(store.health()["ais_stats"]["crc_valid"],1)
        finally:rx.finish()
        self.assertEqual(store.health()["ais"],"not_connected")
        self.assertEqual(len(store.targets()),1)
    def test_default_no_decoder(self):
        import tempfile
        from pathlib import Path
        from pmw.receiver_log import ReceiverLog
        from pmw.receiver_service import ReceiverService
        from pmw.plan_builder import factory_request
        with tempfile.TemporaryDirectory() as d:
            service=ReceiverService(ReceiverLog(Path(d)/"ring",100000),factory_request(standard_capacity=30),standard_capacity=30)
            self.assertFalse(service.ais_decode)
            self.assertEqual(service.snapshot()["ais"],"not_connected")
            self.assertIsNone(service.ais)

    def test_explicit_opt_in_runtime_passthrough(self):
        import tempfile,sys
        from pathlib import Path
        from unittest.mock import patch
        from tools import pluto_runtime
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);capture=root/"capture";capture.touch()
            common=["pmw-runtime","start","--storage",str(root),"--quota-bytes","16000000","--physical-limit","64000000","--reserve-bytes","16000000","--input",str(capture),"--input-format","dma_pages"]
            for opt in ([],["--ais-decode"]):
                with patch.object(sys,"argv",common+opt),patch.object(pluto_runtime,"preflight",return_value={"storage":str(root)}),patch.object(pluto_runtime.os,"chdir"),patch.object(pluto_runtime.os,"execv") as run:
                    pluto_runtime.main()
                    self.assertEqual("--ais-decode" in run.call_args.args[1],bool(opt))
            bad=common.copy();bad[bad.index("dma_pages")]="pmw1"
            with patch.object(sys,"argv",bad+["--ais-decode"]),patch.object(pluto_runtime,"preflight") as preflight:
                self.assertEqual(pluto_runtime.main(),2);preflight.assert_not_called()
