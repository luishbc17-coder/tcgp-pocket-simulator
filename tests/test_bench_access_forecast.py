"""Bench access matters when projecting next-turn attacking value."""
import unittest
from types import SimpleNamespace
from dataclasses import dataclass

from decision_pilot import DecisionPilot


@dataclass
class Mon:
    card: object
    energy: list
    can_retreat: bool = True


class BenchAccessTests(unittest.TestCase):
    def test_bench_attacker_requires_accessible_retreat(self):
        agent = DecisionPilot()
        card = SimpleNamespace(name="Basic", kind="pokemon", stage=0)
        active = Mon(card=card, energy=[])
        bench_mon = Mon(card=card, energy=[])
        foe = SimpleNamespace(active=SimpleNamespace())
        player = SimpleNamespace(zone_next="water", selected_energy="water",
                                 hand=[], retreat_discount=0)
        battle = SimpleNamespace(stadium=None, retreat_cost=lambda *args: 2)
        # Projected instances use dataclasses.replace; distinguish by card.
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
