import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch
from tools.prospective68 import Planner, RuleAgent


class PlanningTests(unittest.TestCase):
    def test_energy_plans(self):
        active, bench, foe = object(), object(), object()
        player = NS(active=active, bench=[bench], energy_types=["fire"], selected_energy="fire")
        battle = NS(current=0, players=[player, NS(active=foe, energy_types=["water"])])
        def target(threat, horizon):
            planner = Planner({}, threat=threat, horizon=horizon)
            planner.battle = battle
            return planner.select_energy_target(player)
        with patch.object(RuleAgent, "select_energy_target", return_value=active), patch(
                "tools.prospective68.power") as power:
            power.side_effect = lambda b,m,d,p,e: int(m is bench and len(e)==2)
            self.assertIs(target(False, True), bench)
            self.assertIs(target(True, False), active)
            power.side_effect = lambda b,m,d,p,e: int(m is foe or (m is bench and bool(e)))
            self.assertIs(target(True, False), bench)
            power.side_effect = lambda b,m,d,p,e: int(bool(e))
            self.assertIs(target(True, True), active)
            player.energy_types.append("water")
            self.assertIs(target(False, True), active)
