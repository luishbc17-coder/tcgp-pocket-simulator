import unittest
from tools.parallel180 import DIMS, schedule, reduce_workers, partner


class ParallelTests(unittest.TestCase):
    def setUp(self):
        self.w = [[0.0]*n for n in DIMS]
        self.parts = [dict(worker=i,games=1000,invalid=0,signature="same",
            outcomes={"left":1000},gradient=[[1.0]*n for n in DIMS]) for i in range(7)]

    def test_seeds_and_seats(self):
        seeds=set()
        for w in range(7):
            for i,j,s,n in schedule(w):
                self.assertNotEqual(i,j)
                self.assertEqual(n%4,0)
                seeds.update(range(s,s+n))
        self.assertEqual(len(seeds),7000)

    def test_merge(self):
        result=reduce_workers(self.parts,"same",self.w)
        self.assertAlmostEqual(result[0][0],0.002)
        self.assertEqual(result,reduce_workers(self.parts[::-1],"same",self.w))
        self.assertEqual(self.w[0][0],0)

    def test_incomplete_and_duplicate(self):
        for parts in (self.parts[:-1],self.parts[:6]+self.parts[:1]):
            with self.assertRaises(ValueError):
                reduce_workers(parts,"same",self.w)

    def test_invalid(self):
        for field,bad in (("games",999),("invalid",1),("signature","other"),("gradient",[])):
            with self.assertRaises(ValueError):
                reduce_workers([dict(self.parts[0],**{field:bad})]+self.parts[1:],"same",self.w)

    def test_profiles(self):
        self.assertNotEqual(partner(self.w,0),partner(self.w,1))
        self.assertEqual(partner(self.w,5),self.w)
