import unittest
from fft_banking import stage_bank,stage_row,addresses

class FFTBankingTest(unittest.TestCase):
    def test_all_stages(self):
        for n in (256,512):
            w=n.bit_length()-1
            for s in range(w):
                locations={(stage_bank(a,s),stage_row(a,s,w)) for a in range(n)}
                self.assertEqual(len(locations),n)
                for k in range(0,n//2,2):
                    a=addresses(n,s,k)+addresses(n,s,k+1)
                    self.assertEqual({stage_bank(x,s) for x in a},set(range(4)))
