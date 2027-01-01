import os
import unittest
from random import Random
from tools.projection525 import (ProjectionAdapter,NativeProjection,python_projection,compact,materialize,valid,extract,KINDS)
from battle_engine import Card,Attack,InPlay,Player
from planning_agent import PlanningAgentV0914
from neural195 import Neural195Direct

class ProjectionTests(unittest.TestCase):
    def fixture(self):
        a=Card('alpha','alpha','pokemon',hp=90,points=1,retreat=1,element='water',attacks=(Attack('a',('water',),30),))
        b=Card('beta','beta','pokemon',hp=100,points=1,retreat=2,element='water',attacks=(Attack('b',('water','colorless'),50),))
        p=Player([],('water',),active=InPlay(a,energy=['water']),bench=[InPlay(b,energy=['water'],entered_active_at=-1)])
        foe=Player([],('water',),active=InPlay(b,energy=['water']))
        return p,foe
    def test_order_and_isolation(self):
        p,_=self.fixture();board=p.all_in_play()
        rows=python_projection(compact(board),2,True,True,5,1,7,0)
        self.assertEqual(len(rows),6)
        a,r,c,projected=rows[1]
        self.assertEqual((a,r,c),(None,1,1))
        ms=[materialize(board,x) for x in projected]
        self.assertEqual([m.card.id for m in ms],['beta','alpha'])
        self.assertEqual(ms[0].entered_active_at,7)
        self.assertEqual(ms[1].energy,[])
        ms[0].energy.append('fire')
        self.assertEqual(board[1].energy,['water'])
        self.assertIs(ms[0].card,board[1].card)
    def test_frozen_methods_and_future(self):
        p,foe=self.fixture()
        a=PlanningAgentV0914(); b=ProjectionAdapter().agent_class(PlanningAgentV0914)()
        self.assertEqual(a._sequence_options(p,foe),b._sequence_options(p,foe))
        self.assertEqual(a._future_best(p.all_in_play(),0,foe.active,p,'water',0,False),
                         b._future_best(p.all_in_play(),0,foe.active,p,'water',0,False))
        self.assertTrue(extract())
        cls=ProjectionAdapter().agent_class(Neural195Direct)
        self.assertIs(cls._sequence_options,Neural195Direct._sequence_options)
        self.assertNotEqual(cls._future_best,Neural195Direct._future_best)
    def test_unsupported(self):
        p,_=self.fixture();p.active.energy=['unexpected']
        self.assertFalse(valid(p.all_in_play(),'water'))
    @unittest.skipUnless(os.getenv('PROJECTION525_LIB'),'native library unavailable')
    def test_native_differential(self):
        native=NativeProjection(os.environ['PROJECTION525_LIB'])
        rng=Random(525)
        for i in range(3000):
            n=rng.randrange(1,9)
            rows=[(j,tuple(rng.randrange(9) for _ in range(rng.randrange(32))),rng.randrange(200),rng.randrange(-1,30)) for j in range(n)]
            args=(rows,rng.randrange(9),bool(rng.randrange(2)),bool(rng.randrange(2)),rng.randrange(1,9),rng.randrange(10),rng.randrange(-1,30),i%2)
            self.assertEqual(native(*args),python_projection(*args))

if __name__=='__main__':unittest.main()
