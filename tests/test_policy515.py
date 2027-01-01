from collections import Counter
import unittest
from tools.policy515 import jobs,WORKERS,MODES,summarize,validate

class TestPolicy515(unittest.TestCase):
    def test_schedule(self):
        rows=[r for w in range(WORKERS) for r in jobs(w)]
        self.assertEqual(len(rows),64)
        self.assertEqual(len(set(r[4] for r in rows)),64)
        self.assertEqual(set(Counter((r[0],r[1],r[5]) for r in rows).values()),{4})
        self.assertEqual(len({(r[0],r[2],r[3]) for r in rows}),16)
    def sample(self):
        task=next(jobs(0))
        arms={}
        for m in MODES:
            raw=dict(result=dict(outcome='draw' if m=='reference' else 'left',points=1,energy=1,turn=5),decisions=[],simulations=1)
            if m=='ismcts4':raw['seed']=task[4]
            arms[m]=dict(trace=raw,wall_seconds=1,cpu_seconds=1)
        return task,dict(schedule=list(task),seed=task[4],arms=arms)
    def test_pair_and_delta(self):
        task,row=self.sample()
        validate(row,task)
        r=summarize([row],'neural195')
        self.assertEqual(r['delta_pp'],50)
        self.assertEqual(r['cluster_bootstrap_95_pp'],[50,50])
    def test_identity_rejected(self):
        task,row=self.sample()
        row['seed']+=1
        with self.assertRaises(ValueError):validate(row,task)
    def test_budget_rejected(self):
        task,row=self.sample()
        row['arms']['ismcts4']['trace']['simulations']=2
        with self.assertRaises(ValueError):validate(row,task)
