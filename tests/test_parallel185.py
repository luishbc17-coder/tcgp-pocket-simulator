import unittest
from tools.parallel185 import DIMS, aggregate, batches


class ScaleTests(unittest.TestCase):
    def test_no_overlapping_games(self):
        seeds = set()
        for w in range(7):
            for c in range(10):
                total = 0
                for i,j,s,n in batches(w,c):
                    self.assertNotEqual(i,j)
                    self.assertEqual(n%4,0)
                    seeds.update(range(s,s+n))
                    total += n
                self.assertEqual(total,1000)
        self.assertEqual(len(seeds),70000)

    def test_aggregation(self):
        parts = [dict(worker=i,signature="ok",invalid=0,games=10000,rounds=[0]*10,
                      outcomes={"draw":10000},weights=[[i/10]*n for n in DIMS]) for i in range(7)]
        self.assertAlmostEqual(aggregate(parts,"ok")[1][0],.3)
        for invalid in (parts[:-1],parts[:-1]+parts[:1]):
            with self.assertRaises(ValueError):
                aggregate(invalid,"ok")
        for k,v in (("invalid",1),("games",9999),("signature","other"),("weights",[])):
            with self.assertRaises(ValueError):
                aggregate([dict(parts[0],**{k:v})]+parts[1:],"ok")
