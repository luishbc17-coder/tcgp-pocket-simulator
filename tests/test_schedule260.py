import unittest
from collections import Counter

from tools.schedule260 import eval_schedule, schedule


class ScheduleTests(unittest.TestCase):
    def test_training(self):
        for start, stop in ((0, 150), (150, 190), (190, 225)):
            pairs = Counter()
            mirrors = Counter()
            for worker in range(start, stop):
                blocks = list(schedule(worker))
                self.assertEqual(blocks, list(schedule(worker)))
                self.assertEqual(len(blocks), 100)
                self.assertEqual(sum(i == j for i, j, _ in blocks), 10)
                for k, (i, j, seed) in enumerate(blocks):
                    self.assertEqual(seed, 350_000_000 + 200 * (worker * 100 + k))
                    self.assertTrue(0 <= i < 96 and 0 <= j < 96)
                    if i == j:
                        mirrors[i] += 1
                    else:
                        pairs[i, j] += 1
            self.assertEqual(len(mirrors), 96)
            self.assertLessEqual(max(mirrors.values()) - min(mirrors.values()), 1)
            self.assertEqual(len(pairs), min(96 * 95, (stop - start) * 90))
            self.assertLessEqual(max(pairs.values()), 2 if start == 0 else 1)

    def test_panels(self):
        for panel in range(5):
            counts = Counter()
            decks = range(panel * 6, panel * 6 + 6)
            for worker in range(panel * 4, panel * 4 + 4):
                blocks = list(eval_schedule(worker))
                self.assertEqual(blocks, list(eval_schedule(worker)))
                self.assertEqual(len(blocks), 25)
                for k, (group, i, j, seed) in enumerate(blocks):
                    self.assertEqual(group, worker * 25 + k)
                    self.assertEqual(seed, 400_000_000 + 200 * group)
                    self.assertIn(i, decks)
                    self.assertIn(j, decks)
                    counts[i, j] += 1
            for i in decks:
                for j in decks:
                    if i == j:
                        self.assertIn(counts[i, j], (1, 2))
                    else:
                        self.assertEqual(counts[i, j], 3)

    def test_invalid_workers(self):
        for fn, limit in ((schedule, 225), (eval_schedule, 20)):
            for worker in (-1, limit):
                with self.assertRaises(ValueError):
                    list(fn(worker))


if __name__ == "__main__":
    unittest.main()
