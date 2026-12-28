import unittest
from battle_engine import Attack, Card, InPlay, Player
from tools.board220 import extras, power, partition


class TestBoard(unittest.TestCase):
    def setUp(self):
        a=Attack("test",("water","colorless"),80)
        self.m=InPlay(Card("a","A","pokemon",hp=70,points=1,attacks=(a,)),energy=["fire"])
        self.p=Player([],("water",),active=self.m,turns_taken=3)
        self.foe=Player([],("fire",),active=InPlay(self.m.card))
        self.o=dict(attach=0,retreat=None,retreat_cost=0,immediate_ko=False)

    def test_affordability(self):
        self.assertEqual(power(self.m,[self.m],None),(0,80))
        self.assertEqual(self.m.energy,["fire"])
        self.m.energy.append("water")
        self.assertEqual(power(self.m,[self.m],None),(80,80))

    def test_visible(self):
        expected=extras(self.p,self.foe,self.o,6)
        self.foe.deck=[self.m.card]
        self.foe.hand=[self.m.card]
        self.assertEqual(extras(self.p,self.foe,self.o,6),expected)
        self.assertEqual(list(map(len,expected)),[6,6,7,3,5])
        self.p.hand=[Card("b","B","pokemon",hp=120,stage=1,evolves_from="A")]
        self.assertEqual(extras(self.p,self.foe,self.o,6)[3],[1,0,.25])
        self.m.evolved_at=6
        self.assertEqual(extras(self.p,self.foe,self.o,6)[3],[0,0,0])

    def test_split(self):
        keys=list(range(337))
        all_decks=sum([partition(keys,keys[:96],i)[0] for i in range(10)],[])
        self.assertEqual(len(set(all_decks)),112)
        with self.assertRaises(ValueError):
            partition(keys,keys[216:312],8)
