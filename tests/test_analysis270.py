import unittest
from tools.analysis270 import summarize, seeds

class Analysis(unittest.TestCase):
    def test_draws_and_interaction(self):
        a=summarize([[0,["draw","left","right","left"],"attach"]])
        self.assertEqual(a["delta_pp"],[50,-50,50])
        self.assertEqual(a["interaction_pp"],50)

    def test_unique(self):
        self.assertEqual(len({s for g in range(500) for s in seeds(g)}),20000)
