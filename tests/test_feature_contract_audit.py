"""Regression contract for existing public feature representations.

Intentionally no production policy changes: identifies incompatible vector
schemas and guards position features against hidden-state leakage.
"""
import unittest

from decision_selector import KINDS, features as decision_features
from position_value import FEATURES, features as position_features


class FeatureContractTests(unittest.TestCase):
    def setUp(self):
        self.state = {
            "turn": 4, "own_points": 1, "opponent_points": 2,
            "hand": ["known"], "energy_used": False,
            "supporter_used": False, "retreated": False,
            "own": [
                {"hp": 80, "energy": ["water"], "status": None, "points": 2},
                {"hp": 60, "energy": [], "status": None, "points": 1},
            ],
            "opponent": [
                {"hp": 90, "energy": ["fire"], "status": None, "points": 2},
            ],
        }

    def test_position_schema_matches_vector(self):
        self.assertEqual(len(FEATURES), 22)
        self.assertEqual(len(position_features(self.state)), len(FEATURES))
        self.assertEqual(len(set(FEATURES)), len(FEATURES))

    def test_position_ignores_opponent_hidden_data(self):
        before = position_features(self.state)
        modified = dict(self.state, opponent_hand=["secret"], opponent_deck=["secret"])
        self.assertEqual(before, position_features(modified))

    def test_decision_vector_is_separate_and_event_scoped(self):
        event = {
            "turn": 4, "points": [1, 2], "kind": "retreat",
            "before": 0, "own": [[80, 1, 0], [60, 0, 0]],
            "opponent": [[90, 1, 0]],
        }
        vector = decision_features(event)
        self.assertEqual(vector[:len(KINDS)], [1, 0, 0, 0])
        self.assertNotEqual(len(vector), len(FEATURES))
        self.assertEqual(vector, decision_features(dict(event, hidden_opponent_hand=["secret"])))

    def test_position_energy_and_hp_are_observable(self):
        before = position_features(self.state)
        changed_active = dict(self.state["own"][0], hp=40, energy=["water", "water"])
        changed = dict(self.state, own=[changed_active, self.state["own"][1]])
        after = position_features(changed)
        self.assertNotEqual(before, after)
        self.assertEqual(after[FEATURES.index("own_hp")], 40 / 150)
        self.assertEqual(after[FEATURES.index("own_energy")], 2 / 3)


if __name__ == "__main__":
    unittest.main()
