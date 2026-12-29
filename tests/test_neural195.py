import unittest
from neural195 import Neural195, Neural195Direct, parameters
from batch_runner import MODE_AGENTS
from policy_duel import POLICIES


class TestNeural195(unittest.TestCase):
    def test_checkpoint(self):
        energy,move,net=parameters()
        self.assertEqual((len(energy),len(move)),(9,5))
        self.assertEqual([a.shape for a in net],[(66,32),(32,),(32,),(1,)])
        self.assertTrue(all(not a.flags.writeable for a in net))

    def test_registration(self):
        for modes in (MODE_AGENTS,POLICIES):
            self.assertIs(modes["neural_195"],Neural195)
            self.assertIsNot(modes["strategic"],Neural195)

    def test_explicit_routing(self):
        from planning_agent import PlanningAgentV0914
        self.assertTrue(PlanningAgentV0914.use_basic_reference)
        self.assertTrue(Neural195.use_basic_reference)
        self.assertFalse(Neural195Direct.use_basic_reference)
        for modes in (MODE_AGENTS,POLICIES):
            self.assertIs(modes["neural_195_direct"],Neural195Direct)
