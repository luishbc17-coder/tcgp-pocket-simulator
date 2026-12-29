import unittest
import tempfile
from pathlib import Path
from collections import Counter
from tools.analysis290 import (assert_frozen,roster,jobs,pairs,summarize,N,START,OPPONENTS)


class ValidationTests(unittest.TestCase):
    def test_freeze(self):
        assert_frozen("tools/gate285.py")
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"changed.py"
            p.write_text("changed")
            with self.assertRaises(ValueError):
                assert_frozen(p)

    def test_rosters_disjoint(self):
        keys=list(range(328))
        learn=keys[:16]+keys[144:192]+keys[248:280]
        panels=roster(keys,learn)
        self.assertEqual([len(x) for x in panels],[30,30])
        self.assertFalse(set(panels[0])&set(panels[1]))
        self.assertFalse(set(learn)&set(panels[0]+panels[1]))
        with self.assertRaises(ValueError):
            roster(keys,learn+[16])

    def test_pairs_no_duplicate_or_missing_deck(self):
        for panel in range(2):
            p=pairs(panel)
            self.assertEqual(len(p),250)
            self.assertEqual(len(set(p)),250)
            self.assertEqual(sum(i==j for i,j in p),25)
            self.assertEqual(len({i for i,j in p}),30)
            self.assertEqual(len({j for i,j in p}),30)

    def test_seed_schedule_balanced(self):
        seen=set();counts=Counter()
        for w in range(20):
            for panel,opp,i,j,s in jobs(w):
                self.assertTrue(0<=i<30 and 0<=j<30)
                self.assertFalse(seen.intersection(s))
                seen.update(s)
                counts[panel,opp]+=len(s)
        self.assertEqual(len(seen),N)
        self.assertEqual(min(seen),START)
        self.assertEqual(max(seen),START+N-1)
        self.assertEqual(list(counts.values()),[10000]*4)
        self.assertEqual(2*N,80000)

    def test_paired_scores_and_draws(self):
        rows=[(0,0,0,1,[1,"draw","left",1]),(0,1,1,0,[2,"left","left",0]),
              (1,0,0,1,[3,"right","draw",2])]
        r=summarize(rows)
        self.assertEqual(r["points"],[1.5,2.5])
        self.assertAlmostEqual(r["delta_pp"],100/3)
        self.assertAlmostEqual(r["relative_pct"],100/1.5)
        self.assertEqual(r["clusters"],2)
        self.assertEqual(r["better"],2)
        self.assertEqual(r["interventions"],3)
        self.assertIsNotNone(r["ci95_exploratory_pp"])
