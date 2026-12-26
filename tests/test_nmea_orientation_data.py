import unittest
from unittest.mock import patch
from pmw.nmea import parse,Receiver

def sentence(body):
    c=0
    for ch in body:c^=ord(ch)
    return "$"+body+"*%02X"%c

class NMEAFreshness(unittest.TestCase):
    def test_hdm_hdg_and_rmc(self):
        self.assertEqual(parse(sentence("HCHDM,359.9,M")),{"magnetic_heading":359.9})
        self.assertEqual(parse(sentence("HCHDG,12.5,,,,")),{"magnetic_heading":12.5})
        self.assertEqual(parse(sentence("HCHDT,22.0,T")),{"heading":22.0})
        r=Receiver("udp://127.0.0.1:10110")
        with patch("pmw.nmea.time.monotonic",return_value=100):
            r.feed(sentence("GPRMC,000000,A,6000.000,N,03000.000,E,3.1,270.0,251226,,,A"))
            r.feed(sentence("HCHDM,350.0,M"))
            d=r.snapshot()
            normalized=r.navigation_fix()
        self.assertEqual(normalized["source"],"nmea")
        self.assertIsNone(normalized["true_heading"])
        self.assertEqual(d["position"],{"lat":60.0,"lon":30.0})
        self.assertEqual((d["magnetic_heading"],d["cog"],d["sog"]),(350.,270.,3.1))
        self.assertTrue(all(d[k] for k in ("position_fresh","heading_fresh","cog_fresh","sog_fresh")))
        with patch("pmw.nmea.time.monotonic",return_value=116):
            d=r.snapshot()
        self.assertFalse(d["valid"])
        self.assertTrue(all(d[k] is None for k in ("position","magnetic_heading","cog","sog")))
        self.assertFalse(any(d[k] for k in ("position_fresh","heading_fresh","cog_fresh","sog_fresh")))
    def test_stationary_empty_cog_does_not_discard_position(self):
        r=Receiver("udp://127.0.0.1:10110")
        r.feed(sentence("GPRMC,000000,A,6000.000,N,02900.000,E,0.0,,251226,,,A"))
        d=r.navigation_fix()
        self.assertTrue(d["position_fresh"]);self.assertEqual(d["sog"],0.0)
        self.assertIsNone(d["cog"]);self.assertFalse(d["cog_fresh"])
        r.feed(sentence("GPVTG,,T,,M,0.0,N,0.0,K,A"))
        self.assertTrue(r.navigation_fix()["position_fresh"]);self.assertIsNone(r.snapshot()["cog"])
    def test_invalid_rmc_clears(self):
        r=Receiver("udp://127.0.0.1:10110")
        r.feed(sentence("GPRMC,000000,A,0000.000,N,00000.000,E,0.0,0.0,251226,,,A"))
        self.assertTrue(r.snapshot()["position_fresh"])
        r.feed(sentence("GPRMC,000001,V,,,,,,,251226,,,N"))
        self.assertFalse(r.snapshot()["position_fresh"])
        self.assertFalse(r.snapshot()["cog_fresh"])
        self.assertFalse(r.snapshot()["sog_fresh"])
