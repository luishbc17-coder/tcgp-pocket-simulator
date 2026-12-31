import unittest
from test_teacher350 import TestEngine,Rival
from test_tactics330 import Prior,snapshot
from test_rolling399 import ThreeTurns
from tools.checkpoint449 import collect,replay,case
from tools.profile444 import SEEDS
from tools.analysis449 import summarize
class CheckpointTest(unittest.TestCase):
    def args(self,rival=Rival):return (Prior,rival,([],[]),((),()),{},SEEDS[0],0,TestEngine,snapshot)
    def test_parity_and_interventions(self):
        d=case(self.args());self.assertGreater(d['parity'],0);self.assertTrue(all(x['exact'] for x in d['rows']));self.assertGreater(d['captures'][1]['changes'],0)
        self.assertGreater(summarize(d['rows'])['speedup'],0)
    def test_later_turn_and_repeat_restore(self):
        args=self.args(ThreeTurns);records,*_=collect(args,False);self.assertGreaterEqual(len(records),2)
        r=records[-1];self.assertEqual(replay(args,r,r['event']['selected'],2,False),replay(args,r,r['event']['selected'],2,True))
        self.assertEqual(replay(args,r,r['event']['selected'],2,True),replay(args,r,r['event']['selected'],2,True))
        r['start']['state']=None
        with self.assertRaisesRegex(ValueError,'Restored turn state mismatch'):replay(args,r,r['event']['selected'],2,True)
if __name__=='__main__':unittest.main()
