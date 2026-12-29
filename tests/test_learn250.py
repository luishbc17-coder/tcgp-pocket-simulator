import json
import unittest

import numpy as np

from tools.learn250 import fit


class Learn250Tests(unittest.TestCase):
    def setUp(self):
        self.x = [1.0] + [0.0] * 35

    def test_empty_is_neutral_and_json_ready(self):
        model = json.loads(json.dumps(fit([]), allow_nan=False))
        self.assertEqual(set(model), {"attack", "setup", "defense", "control", "finish"})
        for w in model.values():
            self.assertEqual(w, [0.0] * 36)

    def test_sparse_and_absent_styles_use_pooled_ridge(self):
        rows = [(self.x, 1, "attack")] * 60 + [(self.x, -.5, "setup")]
        model = fit(rows)
        self.assertAlmostEqual(model["setup"][0], 59.5 / 101)
        self.assertEqual(model["setup"], model["control"])

    def test_opposite_preferences_on_identical_board(self):
        rows = [(self.x, 1, "attack"), (self.x, -1, "defense")] * 80
        model = json.loads(json.dumps(fit(rows), allow_nan=False))
        self.assertGreater(np.dot(self.x, model["attack"]), .025)
        self.assertLess(np.dot(self.x, model["defense"]), -.025)
        self.assertEqual(model["finish"], [0.0] * 36)

    def test_invalid_training_data(self):
        for row in [(self.x[:-1], 1, "attack"), ([np.nan] * 36, 0, "attack"),
                    (self.x, .25, "setup"), (self.x, 1, "unknown"),
                    (self.x, [1], "control"), (self.x, 1)]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                fit([row])


if __name__ == "__main__":
    unittest.main()
