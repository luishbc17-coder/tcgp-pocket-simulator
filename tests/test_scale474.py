import copy
import unittest
from tools.scale474 import BASE,BLOCKS,ORDERS,LEVELS,digest,summarize,validate

def block(i):
    def row(j):
        t=dict(seed=700+j,simulations=1,decisions=[],result={'outcome':'left'})
        return dict(case=j,trace=t,digest=digest(t),schedule=[j],provenance={'same':True},
            engine_seconds=1.,wall_seconds=2.,cpu_seconds=1.,peak_rss_kib=10,worker_pid=5)
    r=[row(j) for j in BLOCKS[i]]
    p={**r[0],'profile':[{'file':'example','self_seconds':1}]}
    return dict(base=BASE,block=i,order=list(ORDERS[i]),cpu_count=4,platform='linux',python='3.12',
        results={str(w):dict(wall_seconds=12/w,rows=copy.deepcopy(r)) for w in LEVELS},profile=p)

class AuditTest(unittest.TestCase):
    def test_exact(self):
        r=summarize([block(0),block(1)])
        self.assertEqual(r['exact_matches'],8);self.assertEqual(r['performance']['4']['speedup'],4)
        self.assertFalse(r['promoted'])
    def test_wrong_trace(self):
        b=block(0);b['results']['4']['rows'][0]['trace']['result']['outcome']='right'
        with self.assertRaises(ValueError):validate(b)
    def test_missing(self):
        b=block(0);b['results']['2']['rows'].pop()
        with self.assertRaises(ValueError):validate(b)
    def test_profile_difference(self):
        b=block(1);b['profile']=copy.deepcopy(b['profile']);b['profile']['trace']['seed']+=1
        with self.assertRaises(ValueError):validate(b)
    def test_duplicate_seeds(self):
        b=block(1)
        for v in b['results'].values():
            r=v['rows'][0];r['trace']['seed']=700;r['digest']=digest(r['trace'])
        b['profile'].update(trace=b['results']['1']['rows'][0]['trace'],digest=b['results']['1']['rows'][0]['digest'])
        with self.assertRaises(ValueError):summarize([block(0),b])
