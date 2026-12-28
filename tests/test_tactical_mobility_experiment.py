import unittest

from tactical_mobility_experiment import MobilityCandidate, rank_legal_candidates, score_candidate


class TacticalMobilityTests(unittest.TestCase):
    def test_preserve_active_when_switch_cannot_attack(self):
        stay = MobilityCandidate("stay", True, .2, .9, 0)
        retreat = MobilityCandidate("retreat", True, .1, .0, .8)
        self.assertEqual(rank_legal_candidates([retreat, stay])[0].action_id, "stay")

    def test_retreat_when_ko_risk_is_high_and_backup_ready(self):
        stay = MobilityCandidate("stay", True, 1, .2, 0)
        retreat = MobilityCandidate("retreat", True, .1, 1, .1)
        self.assertEqual(rank_legal_candidates([stay, retreat])[0].action_id, "retreat")

    def test_illegal_actions_are_excluded(self):
        self.assertEqual(rank_legal_candidates([
            MobilityCandidate("illegal", False, 0, 1, 0),
            MobilityCandidate("stay", True, .3, .5, 0)])[0].action_id, "stay")

    def test_bad_normalization_fails(self):
        with self.assertRaises(ValueError):
            score_candidate(MobilityCandidate("stay", True, 1.2, .5, 0))

    def test_ties_are_stable(self):
        a = MobilityCandidate("a", True, .5, .5, .5)
        b = MobilityCandidate("b", True, .5, .5, .5)
        self.assertEqual([c.action_id for c in rank_legal_candidates([b, a])], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
