from collections import Counter
from unittest import TestCase

from battle_engine import Attack, Battle, Card, InPlay
from c2_training import CHECK, TRAIN
from loss_learning_c2 import ActiveTempo, fit, schedule, TRAIN_SEED, CHECK_SEED
from meta_decks import C2_SLUGS


def field():
    move = Attack('Move', ('water',), 50)
    deck = [Card(str(i), str(i), 'pokemon', hp=100, points=1, element='water',
                 attacks=(move,)) for i in range(20)]
    b = Battle(deck, deck, force_first=0)
    b.begin_turn()
    b.end_turn()
    b.begin_turn()
    p = b.players[b.current]
    p.active = InPlay(deck[0])
    p.bench = [InPlay(deck[1])]
    return b, p


class LossLearningTests(TestCase):
    def test_losses_and_wins_both_count(self):
        cases = dict(a=Counter({'right/left': 9, 'left/right': 8}),
                     b=Counter({'right/left': 5, 'left/draw': 2}),
                     c=Counter({'right/draw': 20}))
        self.assertEqual(fit(cases), ['b'])

    def test_no_overlap(self):
        pool = [s for s in C2_SLUGS if s not in CHECK]
        train = list(schedule(TRAIN, pool, TRAIN_SEED, 4))
        check = list(schedule(CHECK, C2_SLUGS, CHECK_SEED, 8))
        self.assertFalse(any(a in CHECK or b in CHECK for a, b, _, _ in train))
        self.assertEqual(len({s+i for a,b,s,i in train + check}), len(train) + len(check))

    def test_one_change_without_modifying_board(self):
        b, p = field()
        agent = ActiveTempo()
        state = b.rng.getstate()
        self.assertIs(agent._coordinate_action(b, 'energy', p.bench[0]), p.active)
        self.assertIs(agent._coordinate_action(b, 'energy', p.bench[0]), p.bench[0])
        self.assertEqual(p.active.energy, [])
        self.assertEqual(b.rng.getstate(), state)

    def test_skip_when_no_gain(self):
        b, p = field()
        p.active.energy = ['water']
        agent = ActiveTempo()
        self.assertIs(agent._coordinate_action(b, 'energy', p.bench[0]), p.bench[0])
        self.assertIsNone(agent._coordinate_action(b, 'energy', None))
        self.assertIs(agent._coordinate_action(b, 'retreat', p.bench[0]), p.bench[0])
        self.assertFalse(agent.changed)
