import unittest
from collections import Counter
from learning_cycle import partition,schedule,verdict,builder_lists
from position_value import evaluate,features


class Cycle(unittest.TestCase):
    def test_isolation(self):
        g={(a,'x',s):[] for a in 'ab' for s in range(200)}
        t,c=partition(g)
        self.assertTrue(t and c)
        self.assertFalse({k[2] for k in t}&{k[2] for k in c})
        self.assertEqual(t|c,g)

    def test_balance(self):
        p=Counter(schedule(['energy','supporter','tactic:heal','tactic:tool'],
                           dict(energy=300,supporter=0,tactic=0),70))
        self.assertEqual(sum(p.values()),70)
        self.assertGreater(p['supporter'],p['energy'])
        self.assertTrue(p['tactic:tool'] and p['tactic:heal'])

    def test_builder(self):
        r=dict(cards={str(k):2 for k in range(10)},energy_types=['water'])
        self.assertEqual(len(builder_lists(dict(records=[r,r]))),1)

    def test_gate(self):
        c=dict(paired=True,lower=.01,delta=.06)
        h=dict(errors=[],comparisons=dict(learned_vs_champion=c,learned_vs_strategic=c))
        r=dict(validation_previously_seen=[],holdout=h)
        self.assertIn('atingida',verdict(r))
        c['lower']=0
        self.assertNotIn('atingida',verdict(r))
        r['validation_previously_seen']=['a']
        self.assertIn('Exploratório',verdict(r))

    def test_position(self):
        board=[dict(hp=60,energy=[],status='',points=1)]
        s=dict(turn=3,own=board,opponent=board,hand=['a'],energy_used=True,
               supporter_used=False,retreated=False,own_points=0,opponent_points=0)
        self.assertEqual(features(s),features(dict(s,hand=['b'],outcome='right')))
        rows=[dict(deck=str(i%3),rival='r',seed=i,state=dict(s,own_points=2*(i%2)),
                   outcome='left' if i%2 else 'right') for i in range(120)]
        result=evaluate(rows+rows)
        self.assertEqual(result['evaluated_games'],120)
        self.assertLess(result['brier'],result['baseline'])
        with self.assertRaises(ValueError):
            evaluate([dict(r,rival=str((r['seed']+1)%2),deck=str(r['seed']%2)) for r in rows])
