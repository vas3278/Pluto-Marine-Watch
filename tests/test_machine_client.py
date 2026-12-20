import tempfile
import threading
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from pmw.receiver_log import ReceiverLog
from pmw.receiver_http import handler
from pmw.desktop_inbox import Inbox
from pmw.machine_client import MachineClient

class MachineClientTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.log=ReceiverLog(self.root/"rx.sqlite",10000)
        self.inbox=Inbox(self.root/"pc.sqlite")
        self.server=ThreadingHTTPServer(("127.0.0.1",0),handler(self.log,"rx",machine_only=True,tail_seconds=.3))
        self.server.daemon_threads=False
        self.thread=threading.Thread(target=self.server.serve_forever)
        self.thread.start()
        self.addCleanup(self.stop)
        self.client=MachineClient("http://127.0.0.1:"+str(self.server.server_address[1]),self.inbox,"rx")
    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
    def emit(self,n):
        return self.log.append(dict(device_id="rx",boot_id="b",event_id=str(n),sequence=0,type="DATA",frequency_hz=161975000,integrity_valid=True),bytes([n]))
    def test_replay_resume_and_identity(self):
        for n in range(3):
            self.emit(n)
        self.assertEqual(self.client.receive(False),3)
        self.assertEqual(self.client.receive(False),0)
        self.emit(3)
        self.assertEqual(self.client.receive(True),1)
        archive=self.log.archive_id
        self.assertEqual(ReceiverLog(self.log.path,10000).archive_id,archive)
        self.assertEqual(Inbox(self.inbox.path).cursor("rx",archive),4)
        self.assertEqual([p for h,p in self.inbox.read("rx",archive)],[bytes([n]) for n in range(4)])
        self.assertNotEqual(ReceiverLog(self.root/"new.sqlite",10000).archive_id,archive)
    def test_same_dense_route_in_two_device_feeds_is_not_a_global_channel(self):
        old=161975000;custom=155000000
        def put(log,source,frequency,label,plan):
            log.append(dict(device_id=source,boot_id="shared",event_id="same",sequence=0,
                            type="DATA",frequency_hz=frequency,channel=4,channel_label=label,
                            plan_id=plan,integrity_valid=True),b"iq")
        put(self.log,"rx",old,"AIS 1","factory")
        self.assertEqual(self.client.receive(False),1)
        second=ReceiverLog(self.root/"rx2.sqlite",10000)
        put(second,"rx2",custom,"CUSTOM","custom-plan")
        server=ThreadingHTTPServer(("127.0.0.1",0),handler(second,"rx2",machine_only=True))
        thread=threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        url="http://127.0.0.1:"+str(server.server_port)
        with self.assertRaisesRegex(ValueError,"receiver identity mismatch"):
            MachineClient(url,self.inbox,"rx").receive(False)
        self.assertEqual(MachineClient(url,self.inbox,"rx2").receive(False),1)
        for log,src,freq,label,plan in ((self.log,"rx",old,"AIS 1","factory"),
                                           (second,"rx2",custom,"CUSTOM","custom-plan")):
            [(h,p)]=self.inbox.read(src,log.archive_id)
            self.assertEqual((h["frequency_hz"],h["channel"],h["channel_label"],h["plan_id"],p),
                             (freq,4,label,plan,b"iq"))

    def test_eviction(self):
        self.log.quota_bytes=600
        for n in range(12):
            self.emit(n)
        floor=self.log.bounds()["floor"]
        self.assertGreater(floor,0)
        self.assertEqual(self.client.receive(False),0)
        self.assertEqual(self.inbox.cursor("rx",self.log.archive_id),floor)
        self.assertEqual(self.client.receive(False),12-floor)
        self.assertEqual(self.inbox.cursor("rx",self.log.archive_id),12)
    def test_atomic_gap_and_conflicting_replay(self):
        a="archive"
        self.inbox.commit("rx",a,[(dict(cursor=1),b"a")])
        self.inbox.commit("rx",a,[(dict(cursor=1),b"a")])
        with self.assertRaises(ValueError):
            self.inbox.commit("rx",a,[(dict(cursor=2),b"b"),(dict(cursor=4),b"d")])
        self.assertEqual(self.inbox.cursor("rx",a),1)
        with self.assertRaises(ValueError):
            self.inbox.commit("rx",a,[(dict(cursor=1),b"x")])
        self.assertEqual(len(self.inbox.read("rx",a)),1)

if __name__=="__main__":
    unittest.main()
