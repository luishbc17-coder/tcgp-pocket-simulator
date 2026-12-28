import unittest
from tools.registered_deck_policy_comparison import run_policy_comparison


class RegisteredDeckPolicyComparisonTests(unittest.TestCase):
    def test_requires_catalog(self):
        with self.assertRaises(ValueError):
            run_policy_comparison([])

    def test_blocked_decks_not_simulated(self):
        report = run_policy_comparison([{"id": "irrelevant"}], limit=2, games=2)
        self.assertEqual(len(report["matchups"]), 2)
        self.assertTrue(all(m["status"] == "blocked_by_engine_validation"
                            for m in report["matchups"]))
        self.assertFalse(report["promote_to_default_ai"])


    def test_equal_totals_can_hide_reversals(self):
        from tools.registered_deck_policy_comparison import paired
        a = {10: ("left", []), 11: ("right", [])}
        b = {10: ("draw", ["move"]), 11: ("left", [])}
        result = paired(a, b, 2, 10)
        self.assertEqual(result["delta"], 0)
        self.assertEqual(result["gains"], [11])
        self.assertEqual(result["losses"], [10])
        self.assertEqual(result["lost_examples"][0]["decisions"], ["move"])
        self.assertIsNone(result["approximate_ci95"])

    def test_mismatched_seeds_fail(self):
        from tools.registered_deck_policy_comparison import paired
        with self.assertRaises(ValueError):
            paired({1: ("left", [])}, {2: ("left", [])}, 1, 1)

    def test_ties_and_isolated_penalties(self):
        from tools.registered_deck_policy_comparison import select_action
        from tactical_mobility_experiment import MobilityCandidate as C
        stay = C("stay", True, 0, 0, 0)
        for move, penalties in [(C("retreat:0", True, .4, .5, 0), (.15, 0)),
                                (C("retreat:0", True, 0, .5, 1), (0, .15))]:
            self.assertEqual(select_action([stay, move], 0, 0), move)
            self.assertEqual(select_action([stay, move], *penalties), stay)
        self.assertEqual(select_action([C("retreat:0", True, 0, 0, 0), stay], 0, 0), stay)


    def test_preserve_and_project_are_independent(self):
        from tools.registered_deck_policy_comparison import guard_choice
        from tactical_mobility_experiment import MobilityCandidate as C
        stay = C("stay", True, .8, .2, 0)
        switch = C("retreat:0", True, 0, .8, 0)
        args = ([stay, switch], switch)
        scores = {"stay": .2, "retreat:0": .8}
        self.assertEqual(guard_choice(*args, "preserve", {}), stay)
        self.assertEqual(guard_choice(*args, "project", scores), switch)
        self.assertEqual(guard_choice(*args, "combined", scores), stay)
        scores["stay"] = .8
        self.assertEqual(guard_choice(*args, "project", scores), stay)

    def test_preview_respects_first_turn_and_does_not_spend_energy(self):
        from types import SimpleNamespace as NS
        from unittest.mock import patch
        from tools.registered_deck_policy_comparison import preview_attachment
        active = NS(energy=["water"])
        player = NS(energy_used=False, selected_energy="fire", active=active,
                    all_in_play=lambda: [active])
        battle = NS(current=0, first=0, turn=0, players=[player, NS(active=None)])
        args = (battle, [NS(kind="stay", action_id="stay")],
                [NS(action_id="stay", offensive_readiness=0)])
        with patch("experimental_mobility_policy._attack_readiness", return_value=.7) as score:
            self.assertEqual(preview_attachment(*args)["stay"], 0)
            score.assert_not_called()
            battle.turn = 2
            self.assertEqual(preview_attachment(*args)["stay"], .7)
            self.assertEqual(score.call_args.args[1].energy, ["water", "fire"])
            self.assertEqual(active.energy, ["water"])
            player.energy_used = True
            self.assertEqual(preview_attachment(*args)["stay"], 0)


if __name__ == "__main__":
    unittest.main()
