"""Bench access matters when projecting next-turn attacking value."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from decision_pilot import DecisionPilot


class BenchAccessTests(unittest.TestCase):
    def test_bench_attacker_requires_accessible_retreat(self):
        agent = DecisionPilot()
        card = SimpleNamespace(name="Basic", kind="pokemon", stage=0)
        active = SimpleNamespace(card=card, energy=[], can_retreat=True)
        bench_mon = SimpleNamespace(card=card, energy=[])
        foe = SimpleNamespace(active=SimpleNamespace())
        player = SimpleNamespace(zone_next="water", selected_energy="water",
                                 hand=[], retreat_discount=0)
        battle = SimpleNamespace(stadium=None, retreat_cost=lambda *args: 2)
        agent._forecast = lambda *args, **kwargs: {"value": 100.0}
        # Current Active has no useful attack; only the bench is ready.
        def forecast(b, attacker, *args, **kwargs):
            return {"value": 0.0 if attacker.card is active.card and
                    attacker is active else 100.0}
        # Both projected instances use replace(), so distinguish by energy
        # and a separate card identity.
        active.card = SimpleNamespace(name="Active", kind="pokemon", stage=0)
        bench_mon.card = SimpleNamespace(name="Bench", kind="pokemon", stage=0)
        agent._forecast = lambda b, attacker, *args, **kwargs: {
            "value": 100.0 if attacker.card.name == "Bench" else 0.0}
        self.assertAlmostEqual(
            agent._next_value(battle, active, [bench_mon], player, foe), 20.0)
        active.energy = ["water", "water"]
        self.assertAlmostEqual(
            agent._next_value(battle, active, [bench_mon], player, foe), 68.0)
        active.can_retreat = False
        self.assertAlmostEqual(
            agent._next_value(battle, active, [bench_mon], player, foe), 20.0)
        self.assertAlmostEqual(
            agent._next_value(battle, active, [bench_mon], player, foe,
                              active_doomed=True), 68.0)


if __name__ == "__main__":
    unittest.main()
