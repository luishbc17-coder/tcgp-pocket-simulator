import unittest
from copy import deepcopy
from test_repeat320 import TwoTurns
from test_support315 import Engine,Prior,snapshot
from tools.release335 import compare
from tools.analysis335 import (MODES,START,N,jobs,roster,valid,aggregate)


class ReleaseTest(unittest.TestCase):
    def test_schedule(self):
        seeds=[s for w in range(20) for *_,ss in jobs(w) for s in ss]
        self.assertEqual(seeds,list(range(START,START+N)))
        self.assertEqual({(p,i) for w in range(20) for p,o,i,j,ss in jobs(w)}, {(p,i) for p in range(2) for i in range(20)})

    def test_roster(self):
        keys=list(range(328));learn=keys[:16]+keys[144:192]+keys[248:280]
        a,b=roster(keys,learn)
        self.assertEqual(len(set(a+b)),40)
        with self.assertRaises(ValueError):roster(keys,learn+[222])

    def test_policies_match_and_decisions_separate(self):
        prod={m:Prior for m in MODES[:3]}
        row=compare(prod,Prior,TwoTurns,([],[]),((),()),{"stage1":"basic"},START,0,Engine,snapshot)
        valid(row)
        self.assertEqual(len(row["actions"]),2)
        self.assertEqual(row["quality"][0]["evolved"],0)
        self.assertEqual(row["quality"][1]["evolved"],1)
        result=aggregate([(0,0,0,1,row)])
        self.assertEqual(result["comparisons"]["prior215"]["delta_pp"],0)
        self.assertEqual(result["first_decision_quality"]["delta"]["evolved"],1)
        self.assertEqual(result["first_decision_quality"]["same_outcome"],1)
        self.assertIn("different_terminal_records",result["comparisons"]["strategic"])

    def test_reject_unobserved_divergence(self):
        prod={m:Prior for m in MODES[:3]}
        row=compare(prod,Prior,TwoTurns,([],[]),((),()),{},START,0,Engine,snapshot)
        valid(row);self.assertEqual(row["actions"],[])
        row["results"]["candidate320"]["outcome"]="right"
        with self.assertRaisesRegex(ValueError,"No-action"):valid(row)

if __name__=="__main__":unittest.main()
