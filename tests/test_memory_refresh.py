import unittest
from deck_memory import empty, next_evolution_seed


class RefreshTests(unittest.TestCase):
    def test_no_history_keeps_seed(self):
        self.assertEqual(next_evolution_seed(empty(), 7), 7)

    def test_avoids_old_phases_and_imported_seeds(self):
        history = {'records':[{'stage':'evolution_validation','seed':80_000_020},
                              {'seed':40_110_020}, {'seed':None}]}
        seed = next_evolution_seed(history, 15)
        self.assertEqual(seed, 220_020)
        self.assertEqual(next_evolution_seed(history, seed), seed)
        self.assertGreater(next_evolution_seed(history, 20_000_020), 20_000_020)
