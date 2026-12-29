from types import SimpleNamespace as NS
from unittest import TestCase

from tools.strategy250 import strategy


def player(points):
    board = [NS(card=NS(points=n)) for n in (1, 2)]
    return NS(points=points, active=board[0], bench=board[1:], all_in_play=lambda: board)


class StrategyTest(TestCase):
    def setUp(self):
        self.p, self.foe = player(0), player(0)
        self.a = dict(attach=0, retreat=None, current_damage=30, immediate_ko=False,
                      survives_worst_visible_reply=True, setup_bonus=0)
        self.b = dict(self.a, attach=1)

    def check_label(self, expected, kind="attach"):
        for a, b in ((self.a, self.b), (self.b, self.a)):
            self.assertEqual(strategy(self.p, self.foe, a, b, kind), expected)

    def test_finish_by_points_or_empty_bench(self):
        self.b["immediate_ko"] = True
        self.p.points = 2
        self.check_label("finish")
        self.p.points = 0
        self.foe.bench.clear()
        self.check_label("finish")

    def test_attack_damage_or_nonterminal_ko(self):
        self.b["current_damage"] = 60
        self.check_label("attack")
        self.b.update(current_damage=30, immediate_ko=True)
        self.check_label("attack")

    def test_defense_accounts_for_promotion(self):
        self.foe.points = 1
        self.b.update(retreat=1, survives_worst_visible_reply=False)
        self.check_label("defense")
        self.a["survives_worst_visible_reply"] = False
        self.check_label("defense")

    def test_setup_preserves_damage(self):
        self.b["setup_bonus"] = 10
        self.check_label("setup")

    def test_control_equal_pressure_retreat(self):
        self.a["attach"] = None
        self.b.update(attach=None, retreat=1)
        self.check_label("control", "retreat")
