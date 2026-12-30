import unittest
from tools.decksearch369 import candidates

class RecombinationTests(unittest.TestCase):
    def test_atomic_line(self):
        rows=candidates({"a":2,"b":1},[{"x":2,"y":1}],lambda d:d=={"x":2,"y":1})
        self.assertEqual(len(rows),1)
        self.assertEqual(len(rows[0]["changes"]),3)

    def test_dedup_and_limit(self):
        rows=candidates({"a":2,"b":1},[{"x":2,"y":1}]*2,lambda d:True,limit=2)
        self.assertEqual(len(rows),2)
        self.assertEqual(len({tuple(sorted(r["counts"].items())) for r in rows}),2)
        self.assertTrue(all(sum(r["counts"].values())==3 for r in rows))

    def test_reject_illegal(self):
        self.assertEqual(candidates({"a":2},[{"x":2}],lambda d:False),[])
