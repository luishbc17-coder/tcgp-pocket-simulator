import unittest
from unittest.mock import patch
from tools.value123 import dataset, policy


class ValueTests(unittest.TestCase):
    def test_per_game_weight(self):
        _,y,q = dataset({1:("left",[[1],[2]]),2:("draw",[[3]])})
        self.assertEqual(list(y),[1,1,0])
        self.assertEqual(list(q),[.5,.5,1])

    def test_veto(self):
        class Ref:
            def __init__(self,lines):
                pass

            def _coordinate_action(self,b,k,p):
                return p
        agent=policy(Ref,[1])({})
        with patch("tools.value123.after_retreat",return_value=[0]), patch(
                "tools.value123.features",side_effect=lambda x:x), patch(
                "tools.value123.public_state",side_effect=lambda x:x):
            self.assertIsNone(agent._coordinate_action([1],"retreat","move"))
            self.assertEqual(agent._coordinate_action([0],"retreat","move"),"move")
            self.assertEqual(agent._coordinate_action([1],"energy","move"),"move")
