from types import SimpleNamespace as NS
import unittest
from tools.preference138 import alternatives, family


class Audit(unittest.TestCase):
    def test_conflicts_retained(self):
        rows=[(124000000+i,[1.]*16,1 if i%2 else -1,True) for i in range(24)]
        models,chosen,_,audit=alternatives(rows,[("a",)],rows[:2])
        self.assertEqual(audit["affected"],24)
        self.assertEqual(audit["conflicts"],1)
        self.assertEqual(set(models),{"uniform","family","list","vector"})
        self.assertEqual(chosen,"uniform")

    def test_family(self):
        cards=[NS(kind="pokemon",points=p,name=n) for p,n in [(1,"A"),(2,"C"),(2,"B"),(2,"C")]]
        self.assertEqual(family(cards),("b","c"))
