import unittest
from collections import Counter
from fft_banking import stage_bank, addresses

class FFTWriteBankingTest(unittest.TestCase):
    def test_next_stage_write_ports(self):
        for n in (256,512):
            for s in range(n.bit_length()-2):
                for k in range(0,n//2,2):
                    a=addresses(n,s,k)+addresses(n,s,k+1)
                    counts=Counter(stage_bank(x,s+1) for x in a)
                    self.assertLessEqual(max(counts.values()),2)
