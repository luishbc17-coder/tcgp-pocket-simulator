import unittest
from collections import Counter
from tools.scale215 import schedule


class Schedule(unittest.TestCase):
    def test_partition(self):
        games = [r for i in range(65) for r in schedule(i)]
        self.assertEqual([s for a,b,s in games],list(range(220000000,221300000,200)))
        self.assertEqual(set(a for a,b,s in games),set(range(96)))
        self.assertEqual(set(b for a,b,s in games),set(range(96)))
        self.assertTrue(all(67<=v<=68 for v in Counter(a for a,b,s in games).values()))
        self.assertTrue(any(a==b for a,b,s in games))
        for i in (-1,65):
            with self.assertRaises(ValueError):
                list(schedule(i))
