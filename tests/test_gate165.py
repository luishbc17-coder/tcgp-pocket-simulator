import unittest
from test_audit150 import fixture
from tools.gate165 import clustered, evaluate, reasons


def reports():
    a, b = fixture(), fixture()
    for r in (a,b):
        r["summary"].update(mode="planning",catalog_sha256="same",delta_pp=0,promoted=False)
    b["complete"] = True
    b["summary"].update(previous_cohort=list(range(8)),cohort=list(range(8,16)),
                        new_signatures=8,seed_base=149000000,source_run_148=52306861158)
    for row in b["rows"]:
        row["seed"] += 1000000
        for side in ("left","right"):
            row[side] = str(int(row[side])+8)
    return a,b


class GateTests(unittest.TestCase):
    def test_no_change(self):
        data = evaluate(*reports())
        self.assertFalse(data["eligible_for_review"])
        self.assertEqual(data["runs"][1]["matchup_p"], 1)

    def test_broad_gain(self):
        m = clustered([1]*28)
        self.assertAlmostEqual(m["matchup_p"], 2/2**28)
        self.assertEqual(m["matchup_ci95_pp"], [.5,.5])
        m.update(delta_pp=.5, exact_p=.001, net_excluding_best=27)
        self.assertEqual(reasons(m), [])
        m["worst_pp"] = -2
        self.assertIn("material_regression",reasons(m))

    def test_single_matchup(self):
        self.assertEqual(clustered([10]+[0]*27)["matchup_p"], 1)

    def test_invalid_data(self):
        for key, value in (("delta_pp",1),("seed_base",0),("cohort",list(range(8)))):
            a,b = reports()
            b["summary"][key] = value
            with self.assertRaises(ValueError):
                evaluate(a,b)
        a,b = reports()
        a["rows"][0]["baseline_wins"] = 101
        with self.assertRaises(ValueError):
            evaluate(a,b)
