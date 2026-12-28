from dataclasses import dataclass, replace
import unittest
from tools.point_mobility148 import Choice, choose, improves, select_cohort, outcome_delta

@dataclass
class Proof:
    result: str = "ongoing"
    own_points: int = 0
    enemy_points: int = 0
    def rank(self):
        return ({"win":3,"ongoing":2,"draw":1,"loss":0}[self.result],
                self.own_points-self.enemy_points,self.own_points)

class PointMobilityTests(unittest.TestCase):
    def setUp(self):
        self.stay = Choice("stay",None,0,.4,False,Proof())
        self.move = Choice("retreat:0",1,1,.3,False,Proof(own_points=1))

    def test_clear_point_gain(self):
        self.assertEqual(choose(self.stay,[self.stay,self.move]),self.move)

    def test_guardrails(self):
        for bad in (replace(self.move,cost=2), replace(self.move,risk=.6),
                    replace(self.move,exposed=True), replace(self.move,proof=None),
                    replace(self.move,proof=Proof(own_points=1,enemy_points=1)),
                    replace(self.move,proof=Proof())):
            self.assertFalse(improves(self.stay,bad))
        self.assertFalse(improves(replace(self.stay,proof=None),self.move))

    def test_immediate_win_has_priority(self):
        win = replace(self.move,proof=Proof("win",1),risk=1,cost=3,exposed=True)
        self.assertEqual(choose(self.stay,[self.move,win]),win)
        self.assertFalse(improves(replace(self.stay,proof=Proof("win")),win))

    def test_stay_can_replace_costly_retreat(self):
        stay = replace(self.stay,proof=Proof(own_points=2),risk=.2)
        self.assertEqual(choose(self.move,[stay,self.move]),stay)

    def test_disjoint_cohort(self):
        import hashlib
        keys = [f"signature{i}" for i in range(80)]
        old = set(sorted(keys,key=lambda s:hashlib.sha256(s.encode()).digest())[:64])
        self.assertFalse(old.intersection(select_cohort(keys)))
        self.assertEqual(select_cohort(keys),select_cohort(list(reversed(keys))))
        with self.assertRaises(ValueError):
            select_cohort(keys[:64])

    def test_outcomes_and_unexplained_divergence(self):
        baseline = {"events":[], "points":1,"opponent_points":3,"turns":12}
        changed = {"events":[{"before":"stay","after":"retreat:0","attack_reproved":True}],
                   "points":3,"opponent_points":1,"turns":9}
        out = outcome_delta({1:("right",baseline),2:("right",baseline)},
                            {1:("left",changed),2:("right",baseline)})
        self.assertEqual(out["gains"],[1])
        self.assertEqual(out["point_delta"],4)
        self.assertEqual(out["turn_delta"],-3)
        self.assertEqual(out["attack_reproved"],1)
        with self.assertRaises(ValueError):
            outcome_delta({1:("right",baseline)},{1:("left",baseline)})
        with self.assertRaises(ValueError):
            outcome_delta({1:("right",baseline)}, {})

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
                     supporter_used=True,energy_used=True)
        foe = Player([],("fire",),active=enemy,bench=[reserve])
        b = object.__new__(Battle)
        b.players, b.current, b.turn, b.first = [own,foe],0,4,0
        b.finished,b._in_turn,b.stadium,b.winner,b.log = False,True,None,None,[]
        b.rng = Random(148)
        before = b.rng.getstate()
        trial = policy(MODE_AGENTS["planning"], True)({})
        control = policy(MODE_AGENTS["planning"], False)({})
        self.assertIsNone(control._coordinate_action(b,"retreat",None))
        self.assertIs(trial._coordinate_action(b,"retreat",None),incoming)
        self.assertIs(own.active,active)
        self.assertEqual(own.bench,[incoming])
        self.assertEqual(own.points,0)
        self.assertEqual(own.active.energy,["fire"])
        self.assertEqual(b.rng.getstate(),before)
        self.assertTrue(trial._point_pending)

    def test_terminal_record_before_first_turn_and_reversed_seat(self):
        from importlib.util import find_spec
        if find_spec("battle_engine") is None:
            self.skipTest("engine checkout unavailable; exercised in GitHub Actions")
        from types import SimpleNamespace
        from batch_runner import MODE_AGENTS, _final_experience_record
        from tools.point_mobility148 import policy

        agent = policy(MODE_AGENTS["planning"], False)({})
        battle = SimpleNamespace(players=[SimpleNamespace(points=3), SimpleNamespace(points=0)],
                                 turn=1, finished=True, current=0)
        # The left agent occupies seat 1 and has not played any turn.
        record = _final_experience_record(agent, battle, 1)
        self.assertEqual(record, dict(events=[], points=0, opponent_points=3, turns=1))
        self.assertEqual(_final_experience_record(agent, battle, 0)["points"], 3)
        self.assertEqual(outcome_delta({1: ("right", record)}, {1: ("right", record)})["delta"], 0)
        legacy = SimpleNamespace(training_records=["legacy"])
        self.assertEqual(_final_experience_record(legacy, battle, 1), ["legacy"])
