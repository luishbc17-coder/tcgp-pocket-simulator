import unittest
from collections import Counter
from tools.analysis429 import jobs,WORKERS,N,START,select_ordinary,switch,measurement
from tools.analysis424 import jobs as previous
from tools.guarded379 import SELECT

class Shadow(unittest.TestCase):
    def test_schedule(self):
        rows=[r for w in range(WORKERS) for r in jobs(w)]
        self.assertEqual([r[4] for r in rows],list(range(START,START+N)))
        self.assertEqual(Counter((p,o) for p,o,*_ in rows),{(0,0):40,(0,1):40,(1,0):40,(1,1):40})
        for w in range(WORKERS):self.assertFalse(set(r[-1] for r in jobs(w))&set(r[-1] for r in previous(w)))
    def test_choice(self):
        a=['right']*SELECT;b=['left']*SELECT
        self.assertTrue(select_ordinary(a,b));self.assertFalse(select_ordinary(b,a));self.assertFalse(select_ordinary(a,a))
        with self.assertRaises(ValueError):select_ordinary(a,b[:-1])
    def test_confirmation_cannot_change_choice(self):
        arm={'root':0,'plan_selection':[['right']*SELECT], 'confirmation':[{'plan':{'outcome':'left'},'carry':{'outcome':'draw'}}],
             'equal_control':{'root':0,'selection':[['right']*48+['left']*SELECT],'confirmation':[{'outcome':'right'}]}}
        self.assertTrue(switch(arm));self.assertEqual(measurement(arm)['delta'],-1)
        arm['equal_control']['confirmation']=[{'outcome':'left'}]
        self.assertTrue(switch(arm));self.assertEqual(measurement(arm)['delta'],0)
if __name__=='__main__':unittest.main()
