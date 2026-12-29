from types import SimpleNamespace as NS
from unittest import TestCase

from tools.risk255 import risk


def player():
    board = [NS(card=NS(points=n), max_hp=120, damage=20, energy=[]) for n in (1, 2)]
    return NS(active=board[0], bench=board[1:], points=1, all_in_play=lambda: board)


class RiskTest(TestCase):
    def setUp(self):
        self.p, self.foe = player(), player()
        self.a = dict(retreat=None, current_damage=20, immediate_ko=False,
                      survives_worst_visible_reply=False)
        self.b = dict(self.a, retreat=1)

    def test_exposed_points_after_retreat_and_no_bench(self):
        self.assertEqual(risk(self.p, self.foe, self.a, self.b, "attach"),
                         [.5, 0., 1., 0., 0.])
        self.p.bench.clear()
        self.assertEqual(risk(self.p, self.foe, self.a, self.a, "retreat")[0], 1.)

    def test_pressure_and_swap_without_mutation(self):
        self.a.update(survives_worst_visible_reply=True)
        self.b.update(survives_worst_visible_reply=True, current_damage=60)
        self.foe.bench[0].energy = ["water"] * 6
        before = repr((self.p, self.foe, self.a, self.b))
        for x, y, left, right in ((self.a, self.b, .25, 1.), (self.b, self.a, 1., .25)):
            values = risk(self.p, self.foe, x, y, "retreat")
            self.assertEqual(values, [0., left, 0., right, 1.])
            self.assertTrue(all(type(v) is float and 0 <= v <= 1 for v in values))
        self.assertEqual(before, repr((self.p, self.foe, self.a, self.b)))

    def test_ko_changes_defender_and_finish_precludes_reply(self):
        self.a.update(immediate_ko=True, survives_worst_visible_reply=True)
        self.b.update(immediate_ko=True)
        self.assertEqual(risk(self.p, self.foe, self.a, self.b, "attach"), [0., 0., 1., 0., 0.])
        self.p.points = 2
        self.assertEqual(risk(self.p, self.foe, self.a, self.b, "attach"), [0.] * 5)
