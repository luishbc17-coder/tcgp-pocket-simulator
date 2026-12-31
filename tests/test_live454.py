import unittest
from test_teacher350 import TestEngine
from test_tactics330 import Prior,snapshot
from test_rolling399 import ThreeTurns
from tools.live454 import compare
from tools.analysis454 import summarize

class LiveTest(unittest.TestCase):
    def test_live_planned_and_carry(self):
        args=(Prior,ThreeTurns,([],[]),((),()),{},765000059,0,TestEngine,snapshot)
        r=compare(args)
        self.assertTrue(r['exact']);self.assertGreater(r['counts']['carry'],0)
        self.assertGreater(r['counts']['training'],0);self.assertGreater(r['counts']['frozen'],0)
        self.assertFalse(summarize([r])['promoted'])
if __name__=='__main__':unittest.main()
