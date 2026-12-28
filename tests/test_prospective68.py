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


class RetreatContextTests(unittest.TestCase):
    def test_points_and_finish(self):
        from tools.prospective68 import defer_switch
        active = NS(card=NS(points=1, stage=0), energy=[])
        incoming = NS(card=NS(points=2))
        player = NS(active=active, points=0)
        foe = NS(active=active, points=1, bench=[incoming])
        args = player, foe, incoming
        self.assertTrue(defer_switch("shield", *args, .1, .9, 0))
        self.assertTrue(defer_switch("context", *args, .1, .9, 0))
        player.points = 2
        self.assertFalse(defer_switch("context", *args, .1, 1, 1))
        self.assertFalse(defer_switch("context", *args, 0, .8, 1))

    def test_investment_and_margin(self):
        from tools.prospective68 import defer_switch
        active = NS(card=NS(points=1, stage=1), energy=["fire", "fire"])
        player = NS(active=active, points=0)
        foe = NS(active=active, points=0, bench=[active])
        args = player, foe, NS(card=NS(points=1))
        self.assertTrue(defer_switch("invested", *args, .4, .7, 1))
        self.assertTrue(defer_switch("context", *args, .4, .7, 1))
        active.energy.pop()
        self.assertFalse(defer_switch("context", *args, .4, .7, 1))


class BeamTests(unittest.TestCase):
    def test_branch_isolation_and_random_rejection(self):
        from random import Random
        from tools.prospective68 import search_turn
        root = NS(current=0, finished=False, _in_turn=True, rng=Random(7), score=0)
        before = root.rng.getstate()
        def apply(state, move):
            if move[0] == "evolve":
                state.rng.random()
                state.score += 10
            else:
                state.score += 1
        with patch("tools.prospective68.moves", return_value=[
                ("attach",0,0), ("retreat",0,0), ("evolve",0,0)]), patch(
                "tools.prospective68.enact", side_effect=apply), patch(
                "tools.prospective68.board_value", side_effect=lambda b:b.score):
            line = search_turn(root)
            self.assertEqual({m[0] for m in line}, {"attach", "retreat"})
            self.assertEqual(len(line), 2)
            self.assertEqual(search_turn(root, depth=1), line[:1])
            self.assertEqual(root.score, 0)
            self.assertEqual(root.rng.getstate(), before)


class SelectiveBeamTests(unittest.TestCase):
    def test_private_state_shared_definitions(self):
        from tools.prospective68 import fork_position
        from battle_engine import Card
        from random import Random
        card = Card(id="t", name="test", kind="pokemon")
        player = NS(deck=[card], hand=[], all_in_play=list, energy=["water"])
        root = NS(players=[player], rng=Random(9))
        child = fork_position(root)
        self.assertIs(child.players[0].deck.pop(), card)
        child.players[0].energy.clear()
        self.assertEqual(player.deck, [card])
        self.assertEqual(player.energy, ["water"])
        self.assertIsNot(root.rng, child.rng)

    def test_equivalent_cards_only_collapse_on_same_target(self):
        from tools.prospective68 import distinct_moves
        state = NS(current=0, players=[NS(hand=["a", "a", "b"])])
        choices = [("evolve", 0, 0), ("evolve", 0, 1), ("evolve", 1, 1),
                   ("evolve", 0, 2), ("attach", 0, 0)]
        with patch("tools.prospective68.moves", return_value=choices):
            self.assertEqual(list(distinct_moves(state)), choices[:1]+choices[2:])
