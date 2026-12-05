import unittest
import numpy as np
from scipy.signal import upfirdn,freqz
from resampler import AudioResampler
from voice import PowerSquelch,SquelchConfig,VoiceChannel
from signals import nfm,noise

class VoiceTests(unittest.TestCase):
    def test_resampler(self):
        x=np.random.default_rng(42).standard_normal(10003)
        a=AudioResampler()
        y=a.push(x)
        b=AudioResampler()
        z=np.concatenate([b.push(c) for c in np.array_split(x,113)])
        np.testing.assert_array_equal(y,z)
        np.testing.assert_allclose(y,upfirdn(a.h,x,up=8,down=25)[:len(y)],atol=2e-12)
        self.assertEqual(len(y),(len(x)*8+24)//25)
        f,H=freqz(a.h/8,worN=65536,fs=400000)
        d=20*np.log10(np.maximum(abs(H),1e-15))
        self.assertGreater(d[f<=3000].min(),-.01)
        self.assertLess(d[f>=8000].max(),-78)

    def test_attack_hang_freeze(self):
        s=PowerSquelch(SquelchConfig(initial_noise_dbfs=-60,attack_blocks=3,hang_blocks=5))
        for _ in range(2):
            self.assertFalse(s.step(.01)["active"])
        self.assertFalse(s.step(1e-6)["active"])
        for _ in range(2):
            self.assertFalse(s.step(.01)["active"])
        self.assertEqual(s.step(.01)["transition"],"start")
        floor=s.noise_dbfs
        for _ in range(100):
            self.assertTrue(s.step(.01)["active"])
        self.assertEqual(s.noise_dbfs,floor)
        for _ in range(4):
            self.assertTrue(s.step(1e-6)["active"])
        self.assertEqual(s.step(1e-6)["transition"],"end")

    def test_voice_preroll(self):
        x=np.r_[noise(120*500,.001,42),nfm(50000,20*500,amplitude=.05),noise(55*500,.001,43)]
        cfg=SquelchConfig(initial_noise_dbfs=-60)
        a=VoiceChannel(config=cfg)
        e=a.push(x)
        self.assertEqual(e[0]["type"],"EVENT_START")
        self.assertEqual(e[0]["audio_sample_index"],22*160)
        self.assertEqual(e[0]["trigger_channel_sample"],120*500)
        self.assertEqual(e[0]["pre_roll_samples"],16000)
        self.assertEqual(e[-1]["type"],"EVENT_END")
        self.assertEqual(e[-1]["audio_sample_index"],190*160)
        blocks=[v for v in e if v["type"]=="AUDIO"]
        self.assertEqual([v["audio_sample_index"] for v in blocks],list(range(22*160,190*160,160)))
        b=VoiceChannel(config=cfg)
        z=[]
        for c in np.array_split(x,73):
            z.extend(b.push(c))
        self.assertEqual([v["type"] for v in e],[v["type"] for v in z])
        np.testing.assert_array_equal(np.concatenate([v["pcm"] for v in blocks]),
                                      np.concatenate([v["pcm"] for v in z if v["type"]=="AUDIO"]))
        with self.assertRaises(ValueError):
            b.push(np.zeros(1),len(x)+1)

    def test_independent_channels(self):
        a=VoiceChannel(config=SquelchConfig(initial_noise_dbfs=-60))
        b=VoiceChannel(config=SquelchConfig(initial_noise_dbfs=-60))
        self.assertTrue(a.push(nfm(50000,1500,amplitude=.1)))
        self.assertEqual(b.push(noise(1500,.001)),[])
