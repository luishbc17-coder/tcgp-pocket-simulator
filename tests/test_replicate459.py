import unittest
from collections import Counter
from test_teacher350 import TestEngine
from test_tactics330 import Prior,snapshot
from test_rolling399 import ThreeTurns
from tools.replicate459 import schedule,four,START,N

class ReplicateTest(unittest.TestCase):
    def test_schedule_balanced(self):
        r=schedule();self.assertEqual(len(r),N)
        self.assertEqual([x[4] for x in r],list(range(START,START+N)))
        self.assertEqual(Counter(x[:2] for x in r),{(0,0):2,(0,1):2,(1,0):2,(1,1):2})
        self.assertEqual(Counter(x[-1] for x in r),{0:2,1:2,2:2,3:2})
        for p in (0,1):self.assertEqual(len({v for x in r if x[0]==p for v in x[2:4]}),8)

    def test_four_exact(self):
        a=(Prior,ThreeTurns,([],[]),((),()),{},START,0,TestEngine,snapshot)
        r=four(a)
        self.assertTrue(r['exact']);self.assertTrue(r['published_adapter_exact'])
        self.assertGreater(r['rollouts'],0);self.assertLessEqual(r['roots'],4)
if __name__=='__main__':unittest.main()
