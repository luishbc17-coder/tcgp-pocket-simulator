import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.report260 import FIRST, read_worker, report


def fixture(worker):
    start = worker * 5000
    return dict(worker=worker, signature="v260", rows=[
        [i // 200, FIRST + i, "LRDDL" if i // 200 % 2 else "LRDDR"]
        for i in reversed(range(start, start + 5000))])


class ReportTest(unittest.TestCase):
    def test_paired_scores_and_group_uncertainty(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for worker in range(20):
                (root / f"eval-{worker}.json").write_text(json.dumps(fixture(worker)))
            metrics = report(root)
            self.assertEqual(metrics["paired_curve"]["500000"]["n"],40000)
            self.assertEqual(metrics, json.loads((root / "metrics260.json").read_text()))
            self.assertEqual(metrics["overall"]["n"], 100000)
            self.assertEqual(len(metrics["results"]), 5)
            for result in metrics["results"].values():
                self.assertEqual(result["wins"], [20000, 0, 0, 0, 10000])
                self.assertEqual(result["draws"], [0, 0, 20000, 20000, 0])
                self.assertEqual(result["final_vs"]["strategic"]["score_delta_pp"], -50)
                self.assertEqual(result["final_vs"]["prior215"]["score_delta_pp"], 50)
                pair = result["final_vs"]["intermediate1"]
                self.assertEqual(pair["score_delta_pp"], 0)
                self.assertEqual(pair["groups_regressed"], 50)
                self.assertEqual(pair["regressed"], 10000)
                lo, hi = pair["cluster_interval_pp"]
                self.assertLess(lo, -5)
                self.assertGreater(hi, 5)

    def test_invalid_shards(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "eval-0.json"
            for change in (
                lambda d: d.update(worker=False),
                lambda d: d.update(signature="other"),
                lambda d: d["rows"].pop(),
                lambda d: d["rows"].__setitem__(0, d["rows"][1]),
                lambda d: d["rows"].__setitem__(0, [25, FIRST + 5000, "LLLLL"]),
                lambda d: d["rows"][0].__setitem__(0, 1),
                lambda d: d["rows"][0].__setitem__(2, "LLLX R"),
                lambda d: d["rows"][0].__setitem__(2, "LLLLX"),
            ):
                data = fixture(0)
                change(data)
                path.write_text(json.dumps(data))
                with self.subTest(change=change), self.assertRaises(ValueError):
                    read_worker(path, 0, "v260")
