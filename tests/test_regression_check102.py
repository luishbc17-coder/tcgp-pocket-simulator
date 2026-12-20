from collections import Counter
from types import SimpleNamespace as Obj
from unittest import TestCase
from unittest.mock import patch

import control101
import regression_check102 as follow


def event(**changes):
    return dict(dict(effect='sabrina', reason='tempo', turn=1, threat=[30, 30]), **changes)


def record(**changes):
    row = dict(seed=5300061000, offset=0, control=[event()], patient=[], skipped=[event()],
               reference='left', original='right', alternative='left')
    return dict(row, **changes)


class FollowUpTests(TestCase):
    def test_no_deck_identity_or_retrospective_outcome_required(self):
        self.assertTrue(follow.defer(event(turn=0)))
        self.assertTrue(follow.defer(event(turn=2, threat=[0, 0])))
        for change in [dict(turn=3), dict(effect='cyrus'), dict(reason='knockout'),
                       dict(threat=[30, 10]), dict(reason='expose')]:
            self.assertFalse(follow.defer(event(**change)))

    def test_real_hook_reopens_later_decision(self):
        p = Obj(supporter_used=False, trainer_locked=False, hand=[Obj(effect='sabrina')])
        battle = Obj(players=[p, Obj(bench=[1])], current=0, finished=False)
        log, skipped = [], []
        with patch.object(control101.Search, '__init__', return_value=None), \
                patch.object(control101.Search, 'choose', return_value=None), \
                patch.object(control101, 'select_control',
                             side_effect=[((0, -1), event()), ((0, -1), event(turn=4))]):
            pilot = follow.PatientPilot({}, log, skipped)
            self.assertIsNone(pilot.choose(battle, p, 'tactic', None))
            self.assertEqual(skipped, [event()])
            self.assertEqual(log, [])
            self.assertEqual(pilot.choose(battle, p, 'tactic', None), (0, -1))
            self.assertIsNone(pilot.choose(battle, p, 'tactic', None))
            self.assertEqual(log, [event(turn=4)])

    def test_preserve_underlying_tactic(self):
        with patch.object(control101.Search, '__init__', return_value=None), \
                patch.object(control101.Search, 'choose', return_value=(1, 2)):
            pilot = follow.PatientPilot({}, [], [])
            self.assertEqual(pilot.choose(Obj(), Obj(), 'tactic', None), (1, 2))
            self.assertFalse(pilot.skipped)

    def test_balanced_seats_separate_populations(self):
        data = follow.tasks()
        self.assertEqual(len({s+r for _, _, s, r in data}), 4712)
        self.assertTrue(all(i != j for i, j, _, _ in data))
        focus = [(i, j, r) for i, j, s, r in data if s < follow.CHECK]
        self.assertEqual(set(i for i, _, _ in focus), set(follow.FOCUS))
        self.assertEqual(set(Counter((i, j, r % 4) for i, j, r in focus).values()), {32})
        self.assertEqual(len({i for i, _, s, _ in data if s >= follow.CHECK}), 42)

    def test_reject_divergent_or_missing_decision(self):
        follow.validate(record())
        for change in [dict(control=[]), dict(skipped=[]), dict(skipped=[event(turn=8)]),
                       dict(patient=[event(), event()]), dict(alternative='right')]:
            with self.assertRaises(ValueError):
                follow.validate(record(**change))

    def test_count_nonwins_and_no_deferral(self):
        rows = [record(), record(offset=1, original='draw', alternative='draw',
                                 patient=[event()], skipped=[])]
        follow.validate(rows[1])
        stats = follow.report(rows)
        self.assertEqual(stats['control_vs_reference']['down'], 2)
        self.assertEqual(stats['patient_vs_control']['up'], 1)
        self.assertEqual(stats['deferred_games'], 1)
