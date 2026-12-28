from types import SimpleNamespace
from collections import Counter
import unittest
from tools.finish151 import blocked, trial_class


class GateTests(unittest.TestCase):
    def test_gate(self):
        hand = []
        p = SimpleNamespace(playable_hand=lambda: hand, supporter_used=False, item_locked=False)
        self.assertIsNone(blocked(p,None))
        hand.append(SimpleNamespace(kind="supporter",effect=""))
        self.assertEqual(blocked(p,None),"supporter_available")
        p.supporter_used=True
        self.assertIsNone(blocked(p,None))
        hand.append(SimpleNamespace(kind="item", effect="x_speed"))
        self.assertEqual(blocked(p,None),"item_route")


class EngineBoundary(unittest.TestCase):
    def test_direct_retreat_uses_public_proof_and_does_not_mutate(self):
        from importlib.util import find_spec
        if find_spec("battle_engine") is None:
            self.skipTest("engine checkout unavailable; exercised in GitHub Actions")
        from types import SimpleNamespace
        from random import Random
        from battle_engine import Battle, Attack, Card, InPlay, Player
        from batch_runner import MODE_AGENTS
        from tools.point_mobility148 import policy

        def mon(name, damage, hp=80):
            card = Card(name,name,"pokemon",hp=hp,points=1,element="fire",
                        attacks=(Attack("generic",("fire",),damage),))
            return InPlay(card,energy=["fire"])

        active, incoming = mon("weak",20),mon("strong",80)
        enemy, reserve = mon("enemy",10,50),mon("reserve",10)
        own = Player([],("fire",),active=active,bench=[incoming],
                     supporter_used=False,energy_used=True)
        foe = Player([],("fire",),active=enemy,bench=[reserve])
        b = object.__new__(Battle)
        b.players, b.current, b.turn, b.first = [own,foe],0,4,0
        b.finished,b._in_turn,b.stadium,b.winner,b.log = False,True,None,None,[]
        b.rng = Random(148)
        own.points = 2
        before = b.rng.getstate()
        trial = trial_class(MODE_AGENTS["planning"], Counter())({})
        control = policy(MODE_AGENTS["planning"], False)({})
        self.assertIsNone(control._coordinate_action(b,"retreat",None))
        self.assertIs(trial._coordinate_action(b,"retreat",None),incoming)
        self.assertIs(own.active,active)
        self.assertEqual(own.bench,[incoming])
        self.assertEqual(own.points,2)
        self.assertEqual(own.active.energy,["fire"])
        self.assertEqual(b.rng.getstate(),before)
        self.assertTrue(trial.verify_finish)
        own.points = 0
        trial = trial_class(MODE_AGENTS["planning"], Counter())({})
        self.assertIsNone(trial._coordinate_action(b,"retreat",None))

        own.active.energy.clear()
        self.assertIs(trial._coordinate_action(b,"retreat",None),incoming)
        self.assertTrue(trial.point_trade)
        own.energy_used = False
        self.assertIsNone(trial._coordinate_action(b,"retreat",None))
        own.energy_used = True
        enemy.card = mon("healthy",10,160).card
        fresh = trial_class(MODE_AGENTS["planning"], Counter())({})
        self.assertIs(fresh._coordinate_action(b,"retreat",None),incoming)
        self.assertEqual(fresh._point_events[-1]["reason"],"damage")
        self.assertIs(own.active,active)


class AttackGuards(unittest.TestCase):
    def test_outcome_order(self):
        from tools.finish151 import better_attack
        base = SimpleNamespace(result="ongoing",own_points=0,enemy_points=0)
        point = SimpleNamespace(result="ongoing",own_points=1,enemy_points=0)
        win = SimpleNamespace(result="win")
        self.assertTrue(better_attack(None,win,False))
        self.assertFalse(better_attack(win,point,True))
        self.assertFalse(better_attack(base,point,False))
        self.assertTrue(better_attack(base,point,True))
        self.assertFalse(better_attack(None,point,True))
