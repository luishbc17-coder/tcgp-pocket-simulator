from dataclasses import dataclass
from types import SimpleNamespace as Obj
from unittest import TestCase
from unittest.mock import Mock, patch

import loss_audit10 as audit


def row(seed, ref, **branches):
    return dict(seed=seed, offset=0, reference=ref,
                branches={k: dict(verified=True, subtype='test', outcome=v)
                          for k, v in branches.items()})


class ReportTests(TestCase):
    def test_overlapping_recoveries_and_uncovered_loss(self):
        data = [row(1, 'right', attack='left', energy='left'),
                row(2, 'right', opening='left'), row(3, 'right'),
                row(4, 'left', energy='right')]
        out = audit.summarize(data)
        self.assertEqual(out['unique_recovered'], 2)
        self.assertEqual(out['multiple'], 1)
        self.assertEqual(out['untested_losses'], 1)
        self.assertEqual(out['executions'], 12)
        self.assertEqual(out['families']['energy']['lost'], 1)
        self.assertEqual(out['families']['attack']['recovered'], 1)

    def test_draws_never_count_as_losses_or_wins(self):
        data = [row(1, 'draw', energy='left'), row(2, 'left', energy='draw'),
                row(3, 'right', energy='draw'), row(4, 'draw', energy='right')]
        out = audit.summarize(data)
        group = out['families']['energy']
        self.assertEqual((out['unique_recovered'], group['lost'], group['recovered']), (0, 0, 0))
        for key in ('draw_to_win', 'win_to_draw', 'loss_to_draw', 'draw_to_loss'):
            self.assertEqual(group[key], 1)

    def test_reject_duplicate_effective_seed(self):
        with self.assertRaises(ValueError):
            audit.summarize([row(20, 'left'), dict(row(18, 'right'), offset=2)])

    def test_reject_invalid_or_unverified_branch(self):
        data = row(20, 'left', energy='right')
        data['branches']['energy']['verified'] = False
        for record in (data, row(4, 'right', attack='unknown'), row(6, 'left', unknown='left')):
            with self.assertRaises(ValueError):
                audit.summarize([record])


class ReplayTests(TestCase):
    def test_switches_once_at_first_eligible_decision(self):
        discovery = audit.Trial()
        self.assertFalse(discovery.visit('attack', 1, 'first'))
        self.assertFalse(discovery.visit('attack', 2, 'last'))
        replay = audit.Trial('attack', discovery.found['attack'])
        self.assertFalse(replay.visit('opening', 0, 'opening'))
        self.assertTrue(replay.visit('attack', 1, 'first'))
        self.assertFalse(replay.visit('attack', 2, 'last'))

    def test_prefix_includes_rng_and_decision(self):
        replay = audit.Trial('energy', (('state', 42), 'target1'))
        with self.assertRaisesRegex(ValueError, 'prefix'):
            replay.visit('energy', ('state', 43), 'target1')
        with self.assertRaisesRegex(ValueError, 'prefix'):
            replay.visit('energy', ('state', 42), 'target2')
        self.assertFalse(replay.switched)

    def test_baseline_parity_is_required(self):
        with patch.object(audit.rs.common, 'run', side_effect=[(['left'], {}), (['right'], {})]):
            with self.assertRaisesRegex(ValueError, 'Instrumentation'):
                audit.evaluate((0, 1, 42, 0))

    def test_missing_intervention_rejected(self):
        def run(i, j, seed, offset, n, factory):
            if factory is not audit.rs.Search:
                pilot = factory({})
                if pilot.trial.target is None:
                    pilot.trial.visit('trainer', 1, {})
            return ['right'], {}

        with patch.object(audit.rs.common, 'run', run), patch.object(audit.rs.Search, '__init__',
                                                                    return_value=None):
            with self.assertRaisesRegex(ValueError, 'Unreached'):
                audit.evaluate((0, 1, 42, 0))

    def test_opening_distinct_card_in_known_hand(self):
        pilot = object.__new__(audit.Probe)
        a, duplicate, other = [Obj(kind='pokemon', stage=0, id=i, ability='', attacks=[], hp=60)
                               for i in ('A', 'A', 'B')]
        hand = (a, duplicate, other)
        args = (hand, hand, ('water',), True)
        with patch.object(audit.rs.Search, 'select_opening', return_value=a):
            pilot.trial = audit.Trial()
            self.assertIs(pilot.select_opening(*args), a)
            pilot.trial = audit.Trial('opening', pilot.trial.found['opening'])
            self.assertIs(pilot.select_opening(*args), other)
            self.assertIs(pilot.select_opening(*args), a)

    def test_energy_projection_keeps_board_and_identity(self):
        @dataclass
        class Mon:
            energy: list

        board = [Mon([]), Mon([])]
        p = Obj(active=board[0], selected_energy='water', energy_used=False,
                all_in_play=lambda: board)
        b = Obj(players=[p, Obj()], current=0, finished=False, turn=4)
        agent = Mock()
        agent._best_route.return_value = {'score': 42}
        self.assertIs(audit.energy_alternative(agent, b, p, board[0]), board[1])
        self.assertEqual(board[1].energy, [])
        self.assertEqual(agent._routes.call_args.args[3][1].energy, ['water'])

    def test_retreat_does_not_force_an_unaffordable_switch(self):
        p = Obj(active=Obj(can_retreat=True, energy=[]), retreated=False, item_locked=True,
                bench=[Obj()], retreat_discount=0)
        b = Obj(finished=False, retreat_cost=lambda *args: 1, stadium=None)
        self.assertIsNone(audit.retreat_alternative(Mock(), b, p, None))


class ConfirmationTests(TestCase):
    def setUp(self):
        import confirm_trainer10 as confirm
        self.confirm = confirm
        self.event = dict(subtype='tactic', before='defer', after='sabrina', verified=True)

    def test_eligibility_is_limited_to_first_trainer_opportunity(self):
        trial = self.confirm.TrainerTrial()
        self.assertFalse(trial.wants('attack'))
        trial.visit('trainer', 0, dict(self.event, after='cyrus'))
        trial.visit('trainer', 1, self.event)
        self.assertFalse(self.confirm.eligible(trial.found['trainer'][1]))

    def test_all_pairs_remain_in_denominator(self):
        rows = [dict(seed=1, offset=0, reference='right', candidate='left', event=self.event),
                dict(seed=2, offset=0, reference='left', candidate='left', event=None)]
        out = self.confirm.report(rows)
        self.assertEqual(out['eligible']['tested'], 1)
        self.assertEqual(out['delta_pp'], 50.0)
        self.assertEqual(out['executions'], 5)

    def test_reject_unexplained_or_wrong_intervention(self):
        for event in (None, dict(self.event, verified=False), dict(self.event, before='research')):
            with self.assertRaises(ValueError):
                self.confirm.report([dict(seed=2, offset=1, reference='left',
                                          candidate='right', event=event)])
