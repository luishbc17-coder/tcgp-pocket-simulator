import unittest
from neural195 import Neural195, parameters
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
