from unittest import TestCase
from battle_engine import Attack, Battle, Card
from loss_choices_c2 import ChoiceProbe, run_choice


def fixture():
    moves = (Attack('A', (), 40), Attack('B', (), 10))
    deck = [Card(str(i), str(i), 'pokemon', hp=100, points=1, element='water',
                 attacks=moves) for i in range(20)]
    return deck, deck, ('water',), ('water',), {}


class ChoiceTests(TestCase):
    def test_replay_requires_identical_prefix(self):
        args = fixture()
        original, cases = run_choice(args, 500, 0, 'collect')
        self.assertEqual(original, run_choice(args, 500, 0, 'control')[0])
        checkpoint = cases['other_attack']
        _, changes = run_choice(args, 500, 0, 'replay', checkpoint, ('other_attack',))
        self.assertEqual(changes, {'other_attack': checkpoint[0]})
        with self.assertRaises(RuntimeError):
            run_choice(args, 500, 0, 'replay', None, ('other_attack',))

    def test_research_only_in_small_eligible_hand(self):
        b = Battle(*fixture()[:4])
        b.begin_turn()
        p = b.players[b.current]
        research = Card('r', 'Research', 'supporter', effect='research')
        p.hand = [research] + p.deck[:5]
        agent = ChoiceProbe({}, lambda name, *_: name == 'early_research')
        agent._researcher_and_puppies_when_useful(b)
        self.assertFalse(p.supporter_used)
        p.hand = [research]
        agent._researcher_and_puppies_when_useful(b)
        self.assertTrue(p.supporter_used)
        self.assertEqual(len(p.hand), 2)

    def test_evolution_opt_in(self):
        b = Battle(*fixture()[:4])
        p = b.players[b.current]
        for skip in (True, False):
            agent = ChoiceProbe({}, lambda name, *_: skip and name == 'skip_evolution')
            self.assertEqual(agent._allow_default_evolution(b, 'evolution', p.active), not skip)
