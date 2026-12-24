"""Reproducible tactical activation probe; not a win-rate benchmark.

Exercise genuine engine actions on deliberately constructed board states, rather
than relying on symmetric random decks where mobility rarely activates.
"""
import json
import unittest
from unittest.mock import patch
from test_stage26_mobility_scenarios import MobilityScenarios
from decision_pilot_fast_projection import DecisionPilotFastProjection

def run():
    scenarios=[]
    for label,score,energy_used in (
        ("below_route_threshold",115,True),
        ("at_route_threshold",116,True),
        ("below_pre_energy_gate",154,False),
        ("at_pre_energy_gate",155,False),
        ("large_advantage",180,False),
    ):
        battle,own,agent=MobilityScenarios().fixture()
        battle.turn=2
        own.energy_used=energy_used
        rows=[{"index":0,"score":100,"finish":False},
              {"index":1,"score":score,"finish":False,"leaf":True,"speeds":0}]
        with patch.object(agent,"_routes",return_value=rows):
            agent._leaf_retreat_when_useful(battle)
        scenarios.append(dict(name=label,score=score,energy_used=energy_used,
                              retreated=own.retreated,active=own.active.card.id,
                              supporter_used=own.supporter_used))
    result={"scenarios":scenarios,"activated":sum(s["retreated"] for s in scenarios),
            "total":len(scenarios),"type":"controlled decision activation, NOT competitive win rate"}
    assert [s["retreated"] for s in scenarios]==[False,True,False,True,True],result
    print(json.dumps(result,indent=2))
    return result

class TacticalActivationTests(unittest.TestCase):
    def test_controlled_scenarios(self):
        self.assertEqual(run()["activated"],3)

if __name__=="__main__":
    run()
