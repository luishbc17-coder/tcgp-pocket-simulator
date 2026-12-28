import unittest
from legal_mobility_actions import enumerate_direct_mobility, apply_direct_mobility, LegalMobilityAction
from tools.stages45_48_counterfactual_batch import checkpoint


class LegalMobilityTests(unittest.TestCase):
    def test_checkpoint_actions_are_legal_and_replayable(self):
        found = next((x for seed in range(133000, 133200)
                      if (x := checkpoint(seed, 6, "mobility", "pressure")) is not None), None)
        self.assertIsNotNone(found)
        battle, _ = found
        actions = enumerate_direct_mobility(battle)
        self.assertEqual(actions[0].action_id, "stay")
        self.assertTrue(any(a.kind == "retreat" for a in actions))
        before = battle.players[battle.current].active
        action = next(a for a in actions if a.kind == "retreat")
        apply_direct_mobility(battle, action)
        self.assertIsNot(battle.players[battle.current].active, before)
        self.assertEqual([a.action_id for a in enumerate_direct_mobility(battle)], ["stay"])
        with self.assertRaises(ValueError):
            apply_direct_mobility(battle, action)

    def test_rejects_non_turn(self):
        class B:
            finished = True
            _in_turn = False
        with self.assertRaises(ValueError):
            enumerate_direct_mobility(B())


if __name__ == "__main__":
    unittest.main()
