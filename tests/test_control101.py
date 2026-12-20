from dataclasses import replace
from random import Random
from unittest import TestCase
from unittest.mock import patch

import benchmark101 as bench
from battle_engine import Attack, Battle, Card, InPlay, Player
import control101 as control
from decision_pilot import DecisionPilot
from pilot_ablation import _state
from verify_sabrina101 import verify


def mon(name, damage=0, attack=40, cost=1, retreat=2, hp=100, points=1):
    hit = Attack('hit', ('water',)*cost, attack)
    card = Card(name, name, 'pokemon', hp=hp, points=points, element='water',
                attacks=(hit,), retreat=retreat)
    return InPlay(card, damage=damage)


def supporter(effect):
    return Card(effect, effect, 'supporter', effect=effect)


class ControlTests(TestCase):
    def setUp(self):
        self.agent = DecisionPilot()
        self.p = Player([], ('water',), active=mon('own'), hand=[supporter('sabrina')])
        self.foe = Player([], ('water',), active=mon('threat', attack=80),
                          bench=[mon('slow', cost=3)])
        self.b = Battle.__new__(Battle)
        self.b.first = self.b.current = 0
        self.b._in_turn = True
        self.b.finished = False
        self.b.turn = 4
        self.b.players = [self.p, self.foe]
        self.b.stadium = self.b.winner = None
        self.b.log = []
        self.b.rng = Random(7)

    def decide(self):
        return control.select_control(self.agent, self.b)

    def test_delay_uses_engine_choice_without_mutation(self):
        original = _state(self.b)
        choice, event = self.decide()
        self.assertEqual(choice, (0, -1))
        self.assertEqual(event['reason'], 'delay')
        self.assertEqual(event['threat'], [80, 0])
        self.assertEqual(_state(self.b), original)
        control.execute_tactic(self.b, self.p, choice)
        self.assertEqual(self.foe.active.card.name, 'slow')
        self.assertTrue(self.p.supporter_used)

    def test_no_hidden_information(self):
        answer = self.decide()
        self.foe.deck = [supporter('cyrus')]
        self.foe.hand = [supporter('research')]
        self.foe.zone_next = 'fire'
        self.p.deck = [supporter('sabrina')]
        self.b.rng.seed(99)
        self.assertEqual(self.decide(), answer)

    def test_cyrus_can_reach_a_different_damaged_target(self):
        self.p.hand.append(supporter('cyrus'))
        self.foe.bench[0].energy = ['water']
        self.foe.bench.append(mon('fragile', damage=70))
        choice, event = self.decide()
        self.assertEqual((choice, event['effect'], event['reason']), ((1, 2), 'cyrus', 'knockout'))
        control.execute_tactic(self.b, self.p, choice)
        self.assertEqual(self.foe.active.card.name, 'fragile')

    def test_sabrina_cannot_direct_the_opponent(self):
        self.foe.bench = [mon('weak', damage=80), mon('strong', attack=120)]
        self.foe.bench[1].energy = ['water']
        self.assertIsNone(self.decide())

    def test_cyrus_damage_and_locks(self):
        self.p.hand = [supporter('cyrus')]
        self.assertIsNone(self.decide())
        self.foe.bench[0].damage = 80
        for attr in ('supporter_used', 'trainer_locked'):
            with patch.object(self.p, attr, True):
                self.assertIsNone(self.decide())
        self.assertIsNotNone(self.decide())
        self.foe.bench.clear()
        self.assertIsNone(self.decide())

    def test_preserve_current_knockout_or_proof(self):
        self.foe.active.damage = 60
        self.assertIsNone(self.decide())
        self.foe.active.damage = 0
        with patch.object(control, '_proof_feasible', return_value=True), \
                patch.object(control, 'find_win', return_value=('proof',)):
            self.assertIsNone(self.decide())

    def test_retreat_and_attack_cannot_spend_one_attachment_twice(self):
        self.foe.active = mon('blocker', cost=3, retreat=1)
        self.foe.bench = [mon('fast', attack=100)]
        self.assertEqual(control.reply_damage(self.agent, self.b, self.p.active, self.foe), 0)
        self.foe.active.energy.append('water')
        self.assertEqual(control.reply_damage(self.agent, self.b, self.p.active, self.foe), 100)

    def test_first_player_no_energy_on_turn_zero(self):
        self.b.turn = 0
        self.assertEqual(control.position(self.agent, self.b).damage, 0)

    def test_exposure_and_tempo_require_safe_target(self):
        before = control.Position(False, 1, 120, 40, 30, 0, 1)
        after = replace(before, remaining=70)
        self.assertEqual(control.advantage(before, after, 6)[1], 'expose')
        self.assertIsNone(control.advantage(before, replace(after, threat=50), 6))
        self.assertIsNone(control.advantage(before, before, 0))
        slower = replace(before, retreat_gap=1)
        self.assertEqual(control.advantage(before, slower, 0)[1], 'tempo')
        self.assertIsNone(control.advantage(before, slower, 6))

    def test_at_most_one_override_and_respect_prior(self):
        pilot = object.__new__(control.ControlPilot)
        pilot.control_log = []
        with patch.object(control.Search, 'choose', side_effect=[(1, 1), None, None]), \
                patch.object(control, 'select_control', return_value=((0, -1), {'turn': 4})) as select:
            choices = [pilot.choose(self.b, self.p, 'tactic', None) for _ in range(3)]
            self.assertEqual(choices, [(1, 1), (0, -1), None])
            select.assert_called_once()

    def test_first_trainer_gate_cannot_be_reopened(self):
        pilot = object.__new__(control.EarlySabrina)
        pilot.seen_trainer = False
        pilot.control_log = []
        self.p.hand = [supporter('research')]
        self.p.deck = [supporter('cyrus')]
        with patch.object(control.Search, 'choose', return_value=None):
            self.assertIsNone(pilot.choose(self.b, self.p, 'supporter', None))
            self.p.hand = [supporter('sabrina')]
            self.assertIsNone(pilot.choose(self.b, self.p, 'tactic', None))


class BenchmarkTests(TestCase):
    def test_tasks(self):
        tasks = bench.tasks()
        self.assertEqual(len({s+r for i, j, s, r in tasks}), 6560)
        self.assertTrue(all(i != j and s >= 4900000000 for i, j, s, r in tasks))
        for k in range(4):
            self.assertEqual(sum(r % 4 == k for i, j, s, r in tasks), 1640)

    def test_invalid_or_unexplained_outcomes(self):
        row = {k: 'left' for k in bench.ARMS}
        row['logs'] = {'early': [], 'candidate': []}
        bench.validate(row)
        for label in bench.ARMS:
            with self.assertRaises(ValueError):
                bench.validate(dict(row, **{label: 'invalid'}))
        with self.assertRaises(ValueError):
            bench.validate(dict(row, candidate='draw'))
        row['logs']['early'] = [{}, {}]
        with self.assertRaises(ValueError):
            bench.validate(row)

    def test_confirmation_checks_turn_as_well_as_outcome(self):
        row = dict(deck=0, rival=1, seed=99, offset=2, candidate='left',
                   event=dict(turn=5, after='sabrina'))
        with patch.object(bench.rs.common, 'run', return_value=(['left'], {})):
            with self.assertRaisesRegex(ValueError, 'Mismatch'):
                verify(row)
