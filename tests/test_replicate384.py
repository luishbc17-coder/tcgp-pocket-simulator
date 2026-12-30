import unittest
from collections import Counter
from tools.replicate384 import panels,jobs,pairs,WORKERS,START,N,decision
from tools.analysis379 import jobs as old_jobs
class TestReplication(unittest.TestCase):
    def test_panels(self):
        keys=list(range(328));learn=keys[:16]+keys[144:192]+keys[248:280]
        a,b=panels(keys,learn);self.assertEqual((len(a),len(b)),(40,12))
        self.assertFalse(set(a)&set(b));self.assertFalse(set(b)&set(learn))
    def test_balanced_schedule(self):
        s=[t for w in range(WORKERS) for t in jobs(w)]
        self.assertEqual([x[4] for x in s],list(range(START,START+N)))
        self.assertEqual(Counter((p,o) for p,o,*_ in s),{(0,0):80,(0,1):80,(1,0):80,(1,1):80})
        self.assertEqual(Counter((p,k%4) for p,*_,k in s),{(p,k):40 for p in range(2) for k in range(4)})
        old={(i,j) for w in range(WORKERS) for _,i,j,*_ in old_jobs(w)}
        a,b=pairs()
        self.assertEqual(len(set(a)),160);self.assertFalse(set(a)&old)
        self.assertEqual(len(set(b)),132)
    def test_gate_requires_both_cohorts_and_compute_control(self):
        g={"states":300,"replication_candidate":True,"delta":.02,"actual_ci95":[-.01,.05]}
        q={"arms":{"guarded":g},"guarded_vs_large_flat":{"delta":.01,"ci95":[.001,.02]},
           "production":{"strategic":{"ci95":[-.01,.05]}}}
        panels={"a":{"arms":{"guarded":{**g,"states":150}}},"b":{"arms":{"guarded":{**g,"states":150}}}}
        self.assertEqual(decision(q,panels)["verdict"],"READY_FOR_OPT_IN_INTEGRATION_TRIAL")
        q["guarded_vs_large_flat"]["ci95"]=[-.01,.02]
        self.assertEqual(decision(q,panels)["verdict"],"REPLICATED_BUT_NEEDS_COMPUTE_CONTROL")
        panels["b"]["arms"]["guarded"]["delta"]=-.01
        self.assertFalse(decision(q,panels)["replicated"])
if __name__=="__main__":unittest.main()
