"""Independent Gaussian NRZI/HDLC fixture and actual-capture replay."""
import math,os,random,struct,unittest,zipfile
from pmw.ais_rx_native import NativeAIS

LIB=os.getenv("PMW_TEST_AIS_LIB")
PAYLOAD=bytes.fromhex("04123456789abcdef0123456789abcdef012345678")
FREQS=(161975000,162025000,156525000)
CFG={"routes":[{"kind":"digital","frequency_hz":f} for f in FREQS]+
      [{"kind":"voice","frequency_hz":156800000+i*25000} for i in range(27)],
     "hop":256,"sample_rate_hz":12800000}

def crc_x25(data):
    crc=0xffff
    for b in data:
        crc^=b
        for _ in range(8):crc=(crc>>1)^(0x8408 if crc&1 else 0)
    return crc^0xffff

def generate(payload,cfo=0,offset=0,noise=0,corrupt=False,ppm=0,initial_phase=0):
    bits=[];ones=0
    check=crc_x25(payload)^int(corrupt)
    for b in payload+struct.pack("<H",check):
        for k in range(8):
            bit=(b>>k)&1;bits.append(bit);ones=ones+1 if bit else 0
            if ones==5:bits.append(0);ones=0
    flag=[0,1,1,1,1,1,1,0]
    bits=[0,1]*12+flag+bits+flag+[0,1]*12
    sym=[];v=1
    for b in bits:
        if not b:v=-v
        sym.append(v)
    # Continuous Gaussian interpolation at 125 samples/bit, BT=.4.
    weights=[]
    for k in range(125):
        weights.append([sum(math.exp(-2*math.pi**2*.4**2*((k-j)/125)**2/math.log(2))
                            for j in range(125*m,125*(m+1))) for m in (-2,-1,0,1,2)])
    phase=initial_phase;out=[];rng=random.Random(741);next_sample=float(offset)
    for k in range(len(sym)*125):
        t,f=divmod(k,125);w=weights[f]
        d=sum(wi*sym[max(0,min(len(sym)-1,t+m))] for wi,m in zip(w,(-2,-1,0,1,2)))/sum(w)
        phase+=(d*2400+cfo)*2*math.pi/(9600*125)
        if k>=next_sample:
            next_sample+=24*(1+ppm/1e6)
            out.append((round(1e6*math.cos(phase)+rng.gauss(0,noise)),round(1e6*math.sin(phase)+rng.gauss(0,noise))))
    out += [(0,0)]*((-len(out))%32)
    return out

def record(ch,k,payload):
    return struct.pack("<IBBBBQ",0x32574d50,2,ch,32,0,k)+payload

def raw_records(raw,ch):
    for off in range(0,len(raw),192):
        assert len(raw[off:off+192])==192
        yield record(ch,off//6,raw[off:off+192])

def records(samples,ch=0,gap=False):
    for k in range(0,len(samples),32):
        yield record(ch,k+int(gap and k>=32),b"".join(
            a.to_bytes(3,"little",signed=True) for x in samples[k:k+32] for a in x))

class Store:
    enabled=False
    def __init__(self):self.got=[]
    def accept(self,*args):self.got.append(args)

@unittest.skipUnless(LIB,"set PMW_TEST_AIS_LIB")
class AISNative(unittest.TestCase):
    def run_rx(self,blocks,cfg=CFG):
        store=Store();r=NativeAIS(cfg,store,LIB)
        stream=b"".join(blocks)
        for k in range(0,len(stream),8168):r.feed(stream[k:k+8168])
        r.finish()
        return store.got,r.error
    def test_crc_oracle(self):self.assertEqual(crc_x25(b"123456789"),0x906e)
    def test_cfo_phase_noise_two_routes(self):
        for cfo in (-1500,0,1500):
            for phase in (0,5,11,17,23):
                with self.subTest(cfo=cfo,phase=phase):
                    samples=generate(PAYLOAD,cfo,phase,noise=80000)
                    groups=zip(records(samples),records(samples,1),records(samples,2))
                    # Extra voice PCM and metric headers from all 27 nonselected routes:
                    # native AIS scans only selected digital IQ, primary parser owns voice chronology.
                    data=[]
                    for k,g in enumerate(groups):
                        data.extend(g)
                        for ch in range(3,30):
                            data.append(struct.pack("<IBBBBQ",0x32574d50,1,ch,32,0,k*32)+bytes(64))
                        if k%16==0:data.append(struct.pack("<IBBBBQ",0x32574d50,3,29,1,16,k*256)+bytes(16))
                    got,error=self.run_rx(data);self.assertIsNone(error)
                    self.assertEqual(got,[(PAYLOAD,len(PAYLOAD)*8,161975000),(PAYLOAD,len(PAYLOAD)*8,162025000)])
    def test_route_disable_preserves_ordinal_and_other_decoder(self):
        data=generate(PAYLOAD)
        store=Store();r=NativeAIS(CFG,store,LIB)
        self.assertTrue(r.can_switch(0))
        r.set_enabled(0,False)
        # Feed both routes, including partial records across calls.
        paired=b"".join(x for p in zip(records(data,0),records(data,1)) for x in p)
        for i in range(0,len(paired),407):r.feed(paired[i:i+407])
        self.assertEqual(store.got,[(PAYLOAD,len(PAYLOAD)*8,162025000)])
        r.set_enabled(0,True)
        padding=bytes(192);ordinal=len(data)
        for ch in (0,1):r.feed(record(ch,ordinal,padding))
        for p in zip(records(data,0),records(data,1)):
            for ch,chunk in enumerate(p):
                # Adjust absolute ordinal; parser still validates every block.
                off=struct.unpack_from("<Q",chunk,8)[0]+ordinal+32
                r.feed(record(ch,off,chunk[16:]))
        r.finish();self.assertIsNone(r.error)
        self.assertEqual(sum(x[2]==161975000 for x in store.got),1)
        self.assertEqual(sum(x[2]==162025000 for x in store.got),2)

    def test_long_frames_and_clock_drift(self):
        rng=random.Random(221)
        for ppm in (-100,100):
            payload=bytes(rng.randrange(256) for _ in range(126))
            each=generate(payload,cfo=1250,offset=rng.randrange(24),noise=50000,ppm=ppm,
                          initial_phase=rng.random()*2*math.pi)
            got,error=self.run_rx(records(each+each));self.assertIsNone(error)
            self.assertEqual(got,[(payload,1008,161975000)]*2)
    def test_repeated_finish_and_sticky_discontinuity(self):
        store=Store();r=NativeAIS(CFG,store,LIB)
        for p in records(generate(PAYLOAD)):r.feed(p)
        handle=r.handle
        self.assertIsNone(r.lib.pmw_ais_finish(handle))
        first=list(store.got);self.assertEqual(len(first),1)
        self.assertIsNone(r.lib.pmw_ais_finish(handle));self.assertEqual(store.got,first)
        self.assertIsNotNone(r.lib.pmw_ais_feed(handle,b"",0,r.callback))
        r.close()
        store=Store();r=NativeAIS(CFG,store,LIB)
        data=iter(records(generate(PAYLOAD),gap=True))
        first=next(data);second=next(data)
        self.assertIsNone(r.lib.pmw_ais_feed(r.handle,first,len(first),r.callback))
        self.assertIsNotNone(r.lib.pmw_ais_feed(r.handle,second,len(second),r.callback))
        self.assertIsNotNone(r.lib.pmw_ais_feed(r.handle,b"",0,r.callback))
        self.assertIsNotNone(r.lib.pmw_ais_finish(r.handle))
        self.assertEqual(store.got,[]);r.close()
    def test_bad_crc_and_discontinuity(self):
        got,error=self.run_rx(records(generate(PAYLOAD,corrupt=True)))
        self.assertEqual(got,[]);self.assertIsNone(error)
        got,error=self.run_rx(records(generate(PAYLOAD),gap=True))
        self.assertEqual(got,[]);self.assertIn("discontinuity",error)
    def test_single_route_and_unavailable(self):
        cfg=dict(CFG,routes=[CFG["routes"][0]])
        got,error=self.run_rx(records(generate(PAYLOAD)),cfg)
        self.assertIsNone(error);self.assertEqual(len(got),1)
        with self.assertRaises(ValueError):
            NativeAIS(dict(cfg,sample_rate_hz=123),Store(),LIB)
        with self.assertRaises(OSError):NativeAIS(cfg,Store(),"/nonexistent/pmw_ais.so")
    @unittest.skipUnless(os.getenv("PMW_TEST_ACTUAL_ZIP"),"actual partial fixture")
    def test_actual_capture(self):
        with zipfile.ZipFile(os.environ["PMW_TEST_ACTUAL_ZIP"]) as z:
            self.assertIsNone(z.testzip())
            got,error=self.run_rx(p for group in zip(raw_records(z.read("IQ1.iq24"),0),raw_records(z.read("IQ2.iq24"),1)) for p in group)
        self.assertIsNone(error);self.assertEqual(got,[])
    def test_primary_acceptance_precedes_auxiliary(self):
        from pmw.dma_ingest_native import consume_native
        class Primary:
            def pmw_native_new(self,*_):return 42
            def pmw_native_free(self,*_):pass
            def pmw_native_iq(self,*_):return 0
            def pmw_native_feed(self,_,page,*args):return b"bad primary" if page==b"bad" else None
            def pmw_native_finish(self,*_):return None
        class Aux:
            def __init__(self):self.pages=[];self.closed=False
            def feed(self,page):self.pages.append(page)
            def finish(self):pass
            def close(self):self.closed=True
        a=Aux()
        with self.assertRaisesRegex(ValueError,"bad primary"):
            consume_native(Primary(),[b"ok",b"bad"],CFG,lambda *_:None,lambda *_:None,lambda *_:None,ais=a)
        self.assertEqual(a.pages,[b"ok"]);self.assertTrue(a.closed)
