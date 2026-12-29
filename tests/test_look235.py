from dataclasses import dataclass
from types import SimpleNamespace
import unittest
from tools.look235 import forecast,projected,finish


@dataclass(frozen=True)
class Move:
    effect:str
    damage:int


class Stub:
    def predicted_damage(self,a,b,m,n,*,stadium=None):
        return m.damage
    def _opponent_threat(self,a,b,m,n):
        return self.predicted_damage(a,b,m,n)
    def _future_best(self,a,i,b,p,z,d,k):
        return dict(score=self.predicted_damage(a,b,z,0),projected_ko=True)


class TestForecast(unittest.TestCase):
    def test_bonus(self):
        attack=Move("stadium_plus_40",100)
        self.assertEqual(projected(attack,None),attack)
        self.assertEqual(projected(projected(attack,1),1).damage,140)
        agent=forecast(Stub,True)()
        agent._context_battle=SimpleNamespace(stadium=1)
        self.assertEqual(agent._opponent_threat(None,None,attack,0),140)
        self.assertEqual(agent._future_best(None,0,SimpleNamespace(card=SimpleNamespace(points=2)),
            SimpleNamespace(points=1),attack,0,False)["score"],205)
        self.assertEqual(agent.predicted_damage(None,None,attack,0),100)

    def test_finish(self):
        self.assertFalse(finish(0,2,True))
        self.assertFalse(finish(2,1,False))
        self.assertTrue(finish(1,2,True))
