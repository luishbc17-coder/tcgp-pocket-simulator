from tools.guard214 import schedule, compare, games
import unittest


class Validation(unittest.TestCase):
    def test_schedule(self):
        batches=[s for i in range(42) for a,b,s in schedule(i)]
        self.assertEqual(len(batches),336)
        self.assertEqual(len({s+j for s in batches for j in range(games(s))}),250000)
        self.assertTrue(all(games(s)%4==0 for s in batches))

    def test_summary(self):
        self.assertEqual(compare([(0,1,0,"lrdd","dllr")]),
                         dict(n=4,ref=1,net=2,pp=25,gains=2,losses=1,draws=[2,1]))
