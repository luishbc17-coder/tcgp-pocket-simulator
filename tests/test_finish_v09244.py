import unittest
from battle_engine import Card
import test_pilot_v0921 as fixtures
import test_sequence_v09243 as seq

class FinishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        seq.SequenceTests.setUpClass()
    def setup_position(self):
        b,p,_=fixtures.PilotTests().fixture(finish=True)
        b.turn=4
        p.turns_taken=3
        p.hand=[Card('c','Candy','item',effect='rare_candy'),
                Card('e','E','pokemon',hp=120,stage=2,evolves_from='Mid',ability='water_shuriken')]
        b.players[1].active.damage=80
        ai=seq.SequenceTests().agent()
        ai.line_map={'mid':'Weak'}
        return ai,b,p
    def test_win(self):
        ai,b,p=self.setup_position()
        ai._guzma_when_useful(b,urgent_only=True)
        self.assertTrue(b.finished)
        self.assertEqual(b.winner,0)
        self.assertEqual(ai.pilot_counts['finish_candy'],1)
    def test_locked(self):
        ai,b,p=self.setup_position()
        p.item_locked=True
        self.assertFalse(ai._winning_ability(b))
        self.assertEqual(len(p.hand),2)
    def test_no_discount(self):
        ai,b,p=self.setup_position()
        p.hand=[]
        p.energy_used=False
        p.active.energy=['water','water']
        p.bench[0].energy=[]
        ai._leaf_retreat_when_useful(b)
        self.assertEqual(ai.pilot_counts['sequence_searches'],1)

class MirrorTests(unittest.TestCase):
    def test_mirror_only_by_request(self):
        from deck_search import SearchRunner
        get,_,base,_,_=seq.evolution_tests.EvolutionTests().setup_data()
        args=(('water',),[('mirror',base,('water',))],{},get,(),None)
        with SearchRunner(*args) as run:
            self.assertIsNone(run.many([base],21,4,'search')[0])
        with SearchRunner(*args,paired=True,allow_mirror=True) as run:
            self.assertEqual(run.many([base],21,4,'compare')[0]['games'],4)
