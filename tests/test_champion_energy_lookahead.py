import unittest
from dataclasses import replace
from unittest.mock import patch

from battle_engine import Card,Attack
from battle_audit import AuditedBattle
from pilot_ablation import _state
from position_value import FEATURES
import champion_energy_lookahead as look


def deck(prefix):
    return [Card(f'{prefix}{i}',f'{prefix}{i}','pokemon',hp=100,points=1,
                 element='water',attacks=(Attack('One',('water',),40),))
            for i in range(10) for _ in range(2)]


def position():
    b=AuditedBattle(deck('L'),deck('R'),('water',),('water',),seed=11,force_first=0)
    b.begin_turn()
    b.end_turn()
    b.begin_turn()
    return b


def compare(b,pool):
    p=b.players[b.current]
    return look.paired_worlds(b,b.current,p.active,p.bench[0],{},pool,[.02]*len(FEATURES))


class LookaheadTests(unittest.TestCase):
    def test_approval_rejects_incomplete_and_high_risk_paths(self):
        self.assertTrue(look.approve([.12]*8))
        self.assertFalse(look.approve([.12]*7))
        self.assertFalse(look.approve([.3]*7+[-.5]))
        self.assertFalse(look.approve([.12]*4+[0.]*4))
        self.assertFalse(look.approve([float('nan')]*8))

    def test_worlds_are_public_only_and_leave_live_state_untouched(self):
        b=position()
        pool=[(tuple(deck('L')),('water',))]
        original=_state(b)
        a=compare(b,pool)
        self.assertEqual(_state(b),original)
        self.assertEqual(a['completed'],2*look.SAMPLES,a)
        # Change hidden opponent identities/order and live RNG; retain public
        # state and both zone sizes. Own future deck ordering is also unknown.
        foe=b.players[1-b.current]
        foe.hand=[replace(c,id=f'hidden-hand-{i}') for i,c in enumerate(foe.hand)]
        foe.deck=[replace(c,id=f'hidden-deck-{i}') for i,c in enumerate(foe.deck)]
        foe.starting_roster=()
        b.players[b.current].deck.reverse()
        b.rng.seed(999999)
        altered=_state(b)
        z=compare(b,pool)
        self.assertEqual(_state(b),altered)
        self.assertEqual(a['deltas'],z['deltas'])
        self.assertEqual(a['accepted'],z['accepted'])

    def test_no_compatible_hypothesis_abstains(self):
        b=position()
        r=compare(b,[])
        self.assertEqual(r['reason'],'no_hypothesis')
        self.assertEqual(r['attempted'],0)
        self.assertFalse(r['accepted'])

    def test_failed_scenario_abstains(self):
        b=position()
        with patch('champion_energy_lookahead.mc.continuation',side_effect=ValueError):
            r=compare(b,[(tuple(deck('L')),('water',))])
        self.assertEqual(r['reason'],'scenario_error')
        self.assertEqual(r['attempted'],1)
        self.assertEqual(r['completed'],0)
        self.assertFalse(r['accepted'])
