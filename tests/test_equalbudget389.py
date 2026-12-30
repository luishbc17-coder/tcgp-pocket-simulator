import unittest
from collections import Counter
from test_teacher350 import TestEngine,Rival
from test_tactics330 import Prior,snapshot
from tools.equalbudget389 import run,validate,EXTRA,POLICY_ROLLOUTS_PER_ACTION
from tools.analysis389 import START,N,WORKERS,jobs,pairs,gate,stats
from tools.replicate384 import pairs as previous_pairs
class TestEqualBudget(unittest.TestCase):
    def test_replay_budget_and_stats(self):
        r=run((Prior,Rival,([],[]),((),()),{},START,0,TestEngine,snapshot))
        validate(r);self.assertIsNotNone(r["anchor"])
        self.assertEqual(r["extra_simulations"],3+len(r["anchor"]["legal"])*EXTRA)
        self.assertEqual(POLICY_ROLLOUTS_PER_ACTION,168)
        r["plain"]={"strategic":r["baseline"]["outcome"],"neural":r["baseline"]["outcome"]}
        q=stats([r]);self.assertEqual(q["equal_policy_rollouts"],168*len(r["anchor"]["legal"]))
        r["extra_simulations"]+=1
        with self.assertRaisesRegex(ValueError,"budget"):validate(r)
    def test_fresh_schedule(self):
        s=[t for w in range(WORKERS) for t in jobs(w)]
        self.assertEqual([x[4] for x in s],list(range(START,START+N)))
        self.assertEqual(Counter((p,o) for p,o,*_ in s),{(0,0):160,(0,1):160,(1,0):160,(1,1):160})
        a,b=pairs();self.assertEqual(len(set(a)),320);self.assertFalse(set(a)&set(previous_pairs()[0]))
        self.assertEqual(len(set(b)),132)
    def test_gate(self):
        g={"states":590,"delta":.01,"ci95":[.002,.018],"actual_ci95":[-.01,.02],"by_kind":{}}
        q={"comparisons":{"matched":g,"unrestricted":dict(g)},"vs_original_flat":{"ci95":[.001,.02]},
            "production":{"strategic":{"ci95":[.01,.10]}}}
        cohorts={k:{"comparisons":{"matched":{**g,"states":295}}} for k in ("a","b")}
        self.assertEqual(gate(q,cohorts)["verdict"],"READY_FOR_OPT_IN_INTEGRATION_TRIAL")
        q["comparisons"]["unrestricted"]["ci95"]=[-.02,-.001]
        self.assertTrue(gate(q,cohorts)["harm"])
if __name__=="__main__":unittest.main()
