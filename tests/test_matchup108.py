from unittest import TestCase
from builder12 import matchup_plan

class TestPlan(TestCase):
    def test_holdout(self):
        rows = [dict(rival=j, seed=100*j, offset=i,
                     outcomes=['right','left'] if j else ['left','draw'])
                for j in (0,1) for i in range(8)]
        def evaluate():
            return matchup_plan(rows,[0,1],2)
        p = evaluate()
        self.assertEqual([d['pick'] for d in p['details']], [0,1])
        self.assertEqual(p['stats']['up'],4)
        for row in rows:
            if row['offset']>=4:
                row['outcomes'] = ['left','right']
        self.assertEqual(evaluate()['stats']['down'],4)
        rows[8]['seed']=0
        with self.assertRaises(ValueError):
            evaluate()
