import unittest,copy
from collections import Counter
from unittest.mock import patch
from test_teacher350 import TestEngine,Rival
from test_tactics330 import Prior,snapshot
from tools.hybrid434 import compare,RuntimeExpanded
from tools.expanded414 import Expanded
from tools.ismcts355 import run_game
from tools.analysis434 import jobs,WORKERS,N,START,validate,stats
from tools.analysis429 import jobs as previous

class HybridTest(unittest.TestCase):
    def args(self):return (Prior,Rival,([],[]),((),()),{},START,0,TestEngine,snapshot)
    def test_schedule(self):
        rows=[r for w in range(WORKERS) for r in jobs(w)]
        self.assertEqual([r[4] for r in rows],list(range(START,START+N)))
        self.assertEqual(Counter((p,o) for p,o,*_ in rows),{(0,0):40,(0,1):40,(1,0):40,(1,1):40})
        for w in range(WORKERS//2):self.assertFalse({r[-1] for i in (0,1) for r in jobs(w*2+i)}&{r[-1] for r in previous(w)})
    def test_live_and_budget(self):
        r=compare(self.args());validate(r);self.assertGreaterEqual(len(r['anchors']),2)
        d=copy.deepcopy(r);d['anchors'][0]['live_root']=-1
        with self.assertRaisesRegex(ValueError,'Live selector mismatch'):validate(d)
        d=copy.deepcopy(r);d['extra_rollouts']+=1
        with self.assertRaisesRegex(ValueError,'Extra budget'):validate(d)
        self.assertGreater(stats([r])['runtime_hybrid'],stats([r])['runtime_frozen'])
    def test_frozen_runtime_parity(self):
        a=Expanded(self.args());b=RuntimeExpanded(self.args());self.assertEqual(run_game(self.args(),a),run_game(self.args(),b));self.assertEqual(a.hooks,b.hooks)
        for x,y in zip(a.anchors,b.anchors):self.assertEqual({k:v for k,v in y.items() if k not in ('simulations','confirmation')},{k:x[k] for k in y if k not in ('simulations','confirmation')})
    def test_forced_fallback_does_not_execute_tree_suffix(self):
        with patch('tools.hybrid434.switch',return_value=True):r=compare(self.args())
        self.assertTrue(all(x['live_method']=='ordinary' and x['suffix_nodes']==0 and x['live_root']==x['equal_control']['root'] for x in r['anchors']))
if __name__=='__main__':unittest.main()
