from unittest import TestCase
from types import SimpleNamespace
from loss_guidance import signal, describe, targeted_choices


def rival(name, lost, won, games=10):
    groups = {'loss': dict(games=games, energy_block=lost, empty_board=games),
              'win': dict(games=games, energy_block=won)}
    return dict(name=name, wins=games, losses=games, match_diagnostics=dict(groups=groups))


class TestLossGuidance(TestCase):
    def test_does_not_target_terminal_or_weak_signals(self):
        for row in [rival('a', 2, 0), rival('a', 3, 0, 3), rival('a', 5, 6),
                    rival('a', 6, 5, 20), dict(name='a', wins=6, losses=4)]:
            self.assertIsNone(signal(dict(rivals=[row])))

    def test_priority_and_separate_confirmation(self):
        screen = dict(rivals=[rival('a', 8, 2), rival('b', 0, 10)])
        self.assertIsNone(signal(screen))
        issue = signal(screen, 'a')
        self.assertEqual(issue['key'], 'energy_block')
        result = describe(issue, ['Transfer'], screen, dict(rivals=[rival('a', 9, 0)]))
        for fragment in ['Transfer', '8/10', '9/10', '90%', '2/10']:
            self.assertIn(fragment, result)

    def test_unique_trainers_matching_issue(self):
        cards = [(SimpleNamespace(id=k, name=name), [role])
                 for k, name, role in [('a','A','survival'), ('b','B','energy_team'),
                                       ('c','B','transfer'), ('d','D','transfer')]]
        self.assertEqual(targeted_choices({'key':'energy_block'}, cards), ['b','d'])
