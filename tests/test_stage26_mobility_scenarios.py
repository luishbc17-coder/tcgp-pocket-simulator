"""Stage 26: targeted deterministic mobility decision scenarios.

These are diagnostic tests, not claims of improved competitive win rate.
"""
import unittest
from unittest.mock import patch
from battle_audit import AuditedBattle
from battle_engine import Card, Attack, InPlay
from decision_pilot_fast_projection import DecisionPilotFastProjection
from test_match_diagnostics import deck


class MobilityScenarios(unittest.TestCase):
    def fixture(self):
        battle=AuditedBattle(deck("a"),deck("b"),seed=7,force_first=0)
        battle.begin_turn()
        own,foe=battle.players
        own.active=InPlay(Card("weak","Weak","pokemon",hp=80,points=1,
                               element="water",retreat=2,
                               attacks=(Attack("Small",("water",),10),)),
                          damage=60,energy=[])
        own.bench=[InPlay(Card("strong","Strong","pokemon",hp=140,points=2,
                               element="water",attacks=(Attack("Hit",("water",),100),)),
                          energy=["water"])]
        foe.active=InPlay(Card("enemy","Enemy","pokemon",hp=100,points=1,
                               element="water",attacks=(Attack("Threat",("water",),50),)),
                          energy=["water"])
        own.hand=[Card("leaf","Leaf","supporter",effect="leaf")]
        own.energy_used=True
        return battle,own,DecisionPilotFastProjection()

    def test_decisive_promotion_via_leaf(self):
        battle,own,agent=self.fixture()
        agent._leaf_retreat_when_useful(battle)
        self.assertEqual(own.active.card.id,"strong")
        self.assertTrue(own.retreated)
        self.assertTrue(own.supporter_used)

    def test_cannot_spend_mobility_when_supporter_already_used(self):
        battle,own,agent=self.fixture()
        own.supporter_used=True
        agent._leaf_retreat_when_useful(battle)
        self.assertEqual(own.active.card.id,"weak")
        self.assertFalse(own.retreated)

    def test_known_immediate_win_keeps_active(self):
        battle,own,agent=self.fixture()
        own.points=2
        own.active.card=Card("finisher","Finisher","pokemon",hp=80,points=1,
                             element="water",retreat=2,
                             attacks=(Attack("Finish",("water",),110),))
        own.active.energy=["water"]
        agent._leaf_retreat_when_useful(battle)
        self.assertEqual(own.active.card.id,"finisher")
        self.assertFalse(own.retreated)

    def test_route_projection_does_not_change_state_or_rng(self):
        battle,own,agent=self.fixture()
        before=(battle.rng.getstate(),own.active,own.active.energy[:],
                own.bench[:],own.hand[:],own.retreat_discount,list(battle.log))
        agent._routes(battle,own,battle.players[1])
        after=(battle.rng.getstate(),own.active,own.active.energy[:],
               own.bench[:],own.hand[:],own.retreat_discount,list(battle.log))
        self.assertEqual(before,after)

    def test_threshold_boundary_identifies_actionable_cases(self):
        agent=DecisionPilotFastProjection()
        def route(score):
            return [{"index":0,"score":100,"finish":False},
                    {"index":1,"score":score,"finish":False}]
        self.assertEqual(agent._best_route(route(109))["index"],0)
        self.assertEqual(agent._best_route(route(110))["index"],0)
        self.assertEqual(agent._best_route(route(115))["index"],0)
        self.assertEqual(agent._best_route(route(116))["index"],1)
        self.assertEqual(agent._best_route(route(125))["index"],1)

    def test_pre_energy_mobility_requires_stronger_advantage(self):
        battle,own,agent=self.fixture()
        own.energy_used=False
        battle.turn=2
        # Isolate the pre-energy resource-spend gate from the route evaluator.
        rows=[{"index":0,"score":100,"finish":False},
              {"index":1,"score":145,"finish":False,"leaf":True,"speeds":0}]
        with patch.object(agent,"_routes",return_value=rows):
            agent._leaf_retreat_when_useful(battle)
        self.assertEqual(own.active.card.id,"weak")
        self.assertFalse(own.supporter_used)


    def test_route_selection_prioritizes_existing_immediate_win(self):
        agent=DecisionPilotFastProjection()
        routes=[{"index":0,"score":100,"finish":True},
                {"index":1,"score":250,"finish":False}]
        self.assertEqual(agent._best_route(routes)["index"],0)

    def test_route_selection_accepts_decisive_promotion(self):
        agent=DecisionPilotFastProjection()
        routes=[{"index":0,"score":100,"finish":False},
                {"index":1,"score":116,"finish":True}]
        self.assertEqual(agent._best_route(routes)["index"],1)

    def test_no_retreat_if_mobility_already_spent(self):
        battle,own,agent=self.fixture()
        own.retreated=True
        before=(own.active,own.bench[:],own.hand[:])
        agent._leaf_retreat_when_useful(battle)
        self.assertEqual((own.active,own.bench[:],own.hand[:]),before)

    def test_pre_energy_gate_allows_sufficient_advantage(self):
        battle,own,agent=self.fixture()
        own.energy_used=False
        battle.turn=2
        rows=[{"index":0,"score":100,"finish":False},
              {"index":1,"score":155,"finish":False,"leaf":True,"speeds":0}]
        with patch.object(agent,"_routes",return_value=rows):
            agent._leaf_retreat_when_useful(battle)
        self.assertEqual(own.active.card.id,"strong")
        self.assertTrue(own.supporter_used)

if __name__=="__main__":
    unittest.main()
