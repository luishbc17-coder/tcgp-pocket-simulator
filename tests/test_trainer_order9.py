from types import SimpleNamespace as Obj
from unittest import TestCase
from unittest.mock import Mock, patch

import trainer_order9 as t


def supporter(effect):
    return Obj(kind='supporter', effect=effect)


class TrainerOrderTests(TestCase):
    def setUp(self):
        self.active = Obj(max_hp=120, damage=40, energy=['water'], poisoned=False, burned=False)
        self.p = Obj(active=self.active, bench=[], deck=[1], supporter_used=False,
                     trainer_locked=False, hand=[supporter('research'), supporter('mars')])
        self.p.playable_hand = lambda: self.p.hand
        self.foe = Obj(active=Obj(), bench=[], points=1, hand=[None]*5)
        self.b = Obj(players=[self.p, self.foe], current=0, finished=False,
                     turn=5, play_trainer=Mock())
        self.agent = object.__new__(t.TrainerOrder)
        self.agent.events = []
        self.agent._forecast = Mock(return_value={'ko': False})
        self.agent._threat = Mock(return_value=100)

    def choose(self, *effects):
        return t.priority(self.agent, self.b, {e: supporter(e) for e in effects})

    def test_locked_spent_or_empty(self):
        for attr, value in [('trainer_locked', True), ('supporter_used', True), ('deck', [])]:
            with patch.object(self.p, attr, value):
                self.assertFalse(t.conflict(self.p, self.foe))

    def test_specialized_supporter_preserved(self):
        self.p.hand.append(supporter('misty'))
        self.assertFalse(t.conflict(self.p, self.foe))

    def test_copycat_threshold(self):
        self.p.hand[0] = supporter('copycat')
        self.foe.hand = [None]*3
        self.assertFalse(t.conflict(self.p, self.foe))
        self.foe.hand.append(None)
        self.assertTrue(t.conflict(self.p, self.foe))

    def test_mars_requires_three_card_reduction(self):
        self.assertEqual(self.choose('mars')[0], 'mars')
        self.foe.hand.pop()
        self.assertIsNone(self.choose('mars'))

    def test_healing_must_survive(self):
        self.assertEqual(self.choose('irida', 'mars')[0], 'irida')
        self.agent._threat.return_value = 120
        self.assertIsNone(self.choose('irida', 'center_lady'))
        self.agent._threat.return_value = 100
        self.active.burned = True
        self.assertEqual(self.choose('irida', 'center_lady')[0], 'center_lady')

    def test_existing_ko_preserved(self):
        self.agent._forecast.return_value = {'ko': True}
        self.assertIsNone(self.choose('mars', 'irida', 'cyrus'))

    def test_cyrus_prefers_points_and_skips_undamaged(self):
        self.foe.bench = [Obj(damage=d, card=Obj(points=p), energy=[])
                          for d, p in [(10, 1), (0, 3), (20, 2)]]
        self.agent._forecast.side_effect = [{'ko': False}, {'ko': True}, {'ko': True}]
        self.assertEqual(self.choose('mars', 'cyrus'), ('cyrus', self.foe.bench[2], 3))

    def test_win_proof_and_once_per_match(self):
        with patch.object(t.rs.Search, '_after_setup'), patch.object(t, '_proof_feasible', return_value=True), \
                patch.object(t, 'find_win', side_effect=[('win',), None]):
            self.agent._after_setup(self.b)
            self.b.play_trainer.assert_not_called()
            self.agent._after_setup(self.b)
            self.agent._after_setup(self.b)
            self.b.play_trainer.assert_called_once_with(self.p.hand[1], target=None)
            self.assertEqual(self.agent.events[0]['held'], ['research'])
