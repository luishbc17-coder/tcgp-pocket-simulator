import unittest
from tools.preference133 import merge, replay


class MemoryTests(unittest.TestCase):
    def test_idempotence_and_conflict(self):
        row=[124000001,[1]*16,1,True]
        self.assertEqual(merge([row],[row]),[row])
        for seed in (124000001,125000001,131000001,133000001):
            with self.assertRaises(ValueError):
                merge([row],[[seed,[1]*16,-1,True]])

    def test_replay(self):
        base={1:("left",[("a",[1],False)])}
        beam={1:("right",[("a",[1],True)])}
        self.assertEqual(replay(base,beam,[0],.5),beam)
        self.assertEqual(replay(base,beam,[0],.6),base)
