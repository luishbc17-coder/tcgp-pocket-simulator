import copy
import unittest
from collections import Counter
from tools.replicate484 import LEVELS,ORDERS,N,schedule,summarize,validate

def fixture():
    rows=[]
    for i,t in enumerate(schedule()):
        anchors=[dict(turn=2,ordinal=3,legal=[0,1],simulations=336,suffix_changes=1),dict(turn=4,ordinal=6,legal=[0,1],simulations=336,suffix_changes=0)]
        trace=dict(anchors=anchors,result={'outcome':'left'},simulations=673)
        runs={str(w):dict(trace=copy.deepcopy(trace),elapsed_seconds=12/w,wall_seconds=12/w,cpu_seconds=12,
            phases=[] if w==1 else [dict(turn=a['turn'],ordinal=a['ordinal'],phase=p,rollouts=n*len(a['legal']),seconds=.1) for a in anchors for p,n in (('discovery',24),('selection',96))]) for w in LEVELS}
        rows.append(dict(schedule=list(t),seed=t[4],order=list(ORDERS[i]),runs=runs))
    return rows

class Replicate484Test(unittest.TestCase):
    def test_schedule(self):
        ts=schedule();self.assertEqual(len(ts),N);self.assertEqual(len(set(t[4] for t in ts)),N)
        self.assertEqual(set(Counter(t[:2] for t in ts).values()),{3})
        self.assertEqual(set(Counter(ORDERS).values()),{2})
        self.assertEqual(Counter(t[5] for t in ts),{0:3,1:3,2:3,3:3})
    def test_success(self):
        v=summarize(fixture());self.assertEqual(v['ready_for_portable_isolation_prototype'],[2,4]);self.assertEqual(v['performance']['4']['cpu_ratio'],1.0);self.assertFalse(v['promoted'])
    def test_regression(self):
        rows=fixture();rows[1]['runs']['4']['trace']['result']['outcome']='right'
        with self.assertRaises(ValueError):summarize(rows)
    def test_gate(self):
        rows=fixture()
        for r in rows:r['runs']['4']['wall_seconds']=15
        self.assertEqual(summarize(rows)['ready_for_portable_isolation_prototype'],[2])
    def test_invalid_phase(self):
        rows=fixture();rows[1]['runs']['2']['phases'][0]['rollouts']+=1
        with self.assertRaises(ValueError):validate(rows[1],1)
