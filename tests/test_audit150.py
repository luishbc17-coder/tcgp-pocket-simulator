import unittest
from itertools import combinations
from tools.audit150 import audit


def fixture():
    rows = []
    for k, (i,j) in enumerate(combinations(range(8),2)):
        for side, (a,b) in enumerate(((i,j),(j,i))):
            rows.append(dict(left=str(a), right=str(b), seed=148000000+k*1000+side*200,
                             gains=[], losses=[], changed=[], changed_games=0, delta=0,
                             baseline_wins=0, trial_wins=0))
    return dict(summary=dict(cohort=list(range(8)), games_per_arm=5600, gains=0, losses=0,
                changed_games=0, regressions=0, baseline_wins=0, trial_wins=0), rows=rows)


class AuditTests(unittest.TestCase):
    def test_draw_to_win_and_concentration(self):
        report = fixture()
        row = report["rows"][0]
        row.update(gains=[row["seed"]], changed_games=1, delta=1, trial_wins=1,
                   changed=[dict(seed=row["seed"], baseline=["draw",{}],
                                 outcome="left", record=dict(events=[{}]))])
        report["summary"].update(gains=1, changed_games=1, trial_wins=1)
        result = audit(report,148)
        self.assertEqual(result["draw_to_left"],1)
        self.assertEqual(result["net_excluding_best"],0)

    def test_bad_data(self):
        for key, bad in (("seed",0),("gains",[148000000]),("delta",1),("left","bad")):
            report = fixture()
            report["rows"][0][key] = bad
            with self.assertRaises(ValueError):
                audit(report,148)
        with self.assertRaises(ValueError):
            audit(fixture(),149)
