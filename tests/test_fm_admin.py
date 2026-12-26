"""New physical controller mode: no calibration/start/recovery/recording dependency."""
import sys,unittest
if sys.platform!="linux":raise unittest.SkipTest("Linux receiver controller")
from unittest.mock import patch
from pmw.admin_service import Admin,run_command
from test_recovery import Fixture,fault

class FMAdmin(unittest.TestCase):
    def test_fixed_command_environment(self):
        for command,ais in (("start_fm",False),("start_fm_ais",True),
                            ("recovery_start_fm_ais",True),("capture_30_fm_ais",True)):
            with patch("pmw.admin_service._run_fixed",return_value=(0,"ok")) as run:
                self.assertEqual(run_command(command),(0,"ok"))
                args,env,timeout=run.call_args.args
                self.assertEqual(args,("/usr/bin/pmw-bench-start",))
                self.assertNotIn("PMW_BENCH_CALIBRATED",env)
                self.assertEqual(env.get("PMW_AIS_DECODE")=="1",ais)
                if command.startswith("capture"):self.assertEqual(env["PMW_AIS_CAPTURE_SECONDS"],"30")
    def test_operator_and_recovery(self):
        commands=[];h=[None]
        def run(a):
            commands.append(a)
            if a=="status":return 0,"PMW bench is stopped." if h[0] is None else "process exists"
            if a in ("stop","recovery_stop"):h[0]=None;return 0,"stopped"
            if a.startswith(("start_fm","recovery_start_fm")):
                h[0]=dict(radio="adapter_connected",boot_id="new",plan_id="p",dma_backend="native",
                          dma_reader_pages_read=20,squelch={"enabled":True,"mode":"fm_noise_v1"},
                          ais_requested=a.endswith("_ais"),ais="waiting_signal")
                return 0,"started"
            raise AssertionError(a)
        a=Admin(run,lambda:h[0],interval=.01,recovery_path=None,stop_intent=lambda:False,fm_sql=True)
        a.capture_status=lambda:None
        a.sample=dict(process_state="stopped")
        with self.assertRaises(ValueError):a.submit({"action":"calibrate","confirm_known_quiet":True})
        self.assertTrue(a.submit({"action":"start"}));a.worker.join(3)
        self.assertEqual(commands,["start_fm"]);self.assertEqual(a.snapshot()["action"]["state"],"success")
        self.assertTrue(a.submit({"action":"restart_fm_ais"}));a.worker.join(3)
        self.assertEqual(commands[-3:],["stop","status","start_fm_ais"])
        self.assertTrue(h[0]["ais_requested"])
        h[0]=fault("lost");h[0]["squelch"]["mode"]="fm_noise_v1"
        a._consider_recovery(h[0],None);a.worker.join(3)
        self.assertEqual(commands[-3:],["recovery_stop","status","recovery_start_fm_ais"])
        self.assertEqual(a.snapshot()["recovery"]["state"],"recovered")
        self.assertNotIn("validate",commands)
