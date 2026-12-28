from tools.guard213 import schedule, compare, GAMES
import unittest


class Validation(unittest.TestCase):
    def test_schedule(self):
        batches=[s for i in range(16) for a,b,s in schedule(i)]
        self.assertEqual(len(batches),224)
        self.assertEqual(len({s+j for s in batches for j in range(GAMES)}),56448)
        self.assertEqual(GAMES%4,0)

    def test_summary(self):
        self.assertEqual(compare([(0,1,0,"lrdd","dllr")]),
                         dict(n=4,ref=1,net=2,pp=25,gains=2,losses=1,draws=[2,1]))
