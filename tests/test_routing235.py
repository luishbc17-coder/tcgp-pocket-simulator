import unittest
from types import SimpleNamespace as N
from tools.routing235 import route


class Stub:
    def configure_own_deck(self,cards):
        self._own_deck_roster=tuple(cards)


class TestRouting(unittest.TestCase):
    def test_eligibility(self):
        basic=[N(kind="pokemon",stage=0),N(kind="item")]
        for enabled in (True,False):
            agent=route(Stub,enabled)()
            agent.configure_own_deck(basic)
            self.assertEqual(bool(agent._own_deck_roster),not enabled)
            evolved=basic+[N(kind="pokemon",stage=1)]
            agent.configure_own_deck(evolved)
            self.assertEqual(agent._own_deck_roster,tuple(evolved))
