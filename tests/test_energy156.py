import unittest
from tools.energy156 import select_reserve


class EnergyTests(unittest.TestCase):
    def test_immediate_priority(self):
        self.assertEqual(select_reserve([(1,2,150),(2,1,50)],False),2)

    def test_thresholds(self):
        self.assertIsNone(select_reserve([(1,2,100)],True))
        self.assertEqual(select_reserve([(1,2,100)],False),1)
        self.assertIsNone(select_reserve([(1,0,100),(2,1,0),(3,3,150)],False))

    def test_stable(self):
        self.assertEqual(select_reserve([(2,1,70),(1,1,70)],True),1)
        self.assertIsNone(select_reserve([],False))
