import unittest
from dataclasses import replace
from copy import deepcopy
from battle_engine import Battle,InPlay,Card,Attack
from test_ablation_v09211 import varied
from test_match_diagnostics import deck
from deck_pilot import planner_from_adaptive,describe
from action_adaptive import fit_adaptive
from self_play import entry,make_agent,policy_id
from training_agent import Profile
from opening_model import FEATURES as OPEN_FEATURES
from turn_combo import fast_draw_policy
from development_model import integrated_policy
from coordinated_pilot import (FEATURES,KINDS,options,coordinated_policy,collect_case,fit)

class CoordinatedTests(unittest.TestCase):
    def setUp(self):
        planner=planner_from_adaptive(entry('base',Profile(energy=True,mobility=True).export(),fit_adaptive([])))
        opening=dict(schema=1,features=list(OPEN_FEATURES),weights=[.01]*len(OPEN_FEATURES),cutoff=.01,reference_id=policy_id(fast_draw_policy(planner)))
        self.base=integrated_policy(planner,opening)
        self.model=dict(schema=1,features=list(FEATURES),reference_id=policy_id(self.base),
                        heads={k:dict(weights=[0.]*(len(FEATURES)-1)+[.5],cutoff=None) for k in KINDS})
    def board(self):
        b=Battle(varied(),deck('rival'),seed=14,force_first=0)
        b.current=0;b.turn=4;b._in_turn=True
        p,f=b.players
        p.active=InPlay(Card('atk','Attacker','pokemon',hp=100,points=1,element='water',attacks=(Attack('Hit',('water','water'),60),)))
        p.bench=[InPlay(Card('bench','Bench','pokemon',hp=80,points=1,element='water',attacks=(Attack('Hit',('water',),20),)))]
        p.turns_taken=2;p.zone_energy='water';p.zone_next='water';p.energy_used=False;p.hand=[]
        f.active=InPlay(Card('foe','Foe','pokemon',hp=120,points=1,element='water',attacks=(Attack('Hit',('water',),40),)))
        f.bench=[]
        return b,p,f
    def test_identity_and_noop(self):
        pol=coordinated_policy(self.base,self.model)
        self.assertNotEqual(policy_id(pol),policy_id(self.base))
        self.assertEqual(describe(pol)['coordinated_reference'],policy_id(self.base))
        agent=make_agent({},pol);b,p,f=self.board()
        self.assertIs(agent._coordinate_action(b,'energy',p.active),p.active)
        with self.assertRaises(ValueError):coordinated_policy(self.base,dict(self.model,reference_id='other'))
        with self.assertRaises(ValueError):coordinated_policy(self.base,dict(self.model,features=[]))
    def test_legal_public_and_no_mutation(self):
        self.model['heads']['energy']['cutoff']=.1
        agent=make_agent({},coordinated_policy(self.base,self.model));b,p,f=self.board();agent._context_battle=b
        snapshot=deepcopy(b.players);rng=b.rng.getstate()
        opts=options(agent,b,'energy',p.active)
        self.assertTrue(opts);self.assertEqual(len(opts[0].features),len(FEATURES))
        self.assertEqual(b.players,snapshot);self.assertEqual(b.rng.getstate(),rng)
        self.assertIs(agent._coordinate_action(b,'energy',p.active),p.bench[0])
        f.hand=[replace(c,id='secret') for c in f.hand];p.deck.reverse();f.deck.reverse();f.zone_next='secret';b.rng.random()
        self.assertEqual(opts,options(agent,b,'energy',p.active))
        p.energy_used=True;self.assertEqual(options(agent,b,'energy',p.active),[])
        p.retreated=True;self.assertEqual(options(agent,b,'retreat',None),[])
    def test_retreat_protects_finishing_attack(self):
        self.model['heads']['retreat']['cutoff']=.1
        agent=make_agent({},coordinated_policy(self.base,self.model));b,p,f=self.board();agent._context_battle=b
        p.active.energy=['water','water'];f.active.damage=100;p.points=2
        self.assertEqual(options(agent,b,'retreat',None),[])
        self.assertIsNone(agent._coordinate_action(b,'retreat',None))
    def test_replay_and_insufficient_data(self):
        rows=[]
        for n,k in enumerate(KINDS):
            r,c=collect_case(varied(),deck('rival'),('water',),('water',),{},self.base,15470+n,n,k)
            if r:rows.append(r);self.assertEqual(c,2+len(r['alternatives']))
            else:self.assertEqual(c,1)
        m=fit(rows,policy_id(self.base))
        self.assertTrue(all(h['cutoff'] is None for h in m['heads'].values()))
    def test_paired_reference(self):
        from unittest.mock import patch
        from test_evolution_v0919 import EvolutionTests
        from sequence_benchmark import benchmark
        get,core,cards,opt,rivals=EvolutionTests().setup_data()
        policy=coordinated_policy(self.base,self.model)
        with patch('sequence_benchmark._compiler',return_value=get):
            report=benchmark(cards,{'focus':2},['water'],['focus'],core,core,rivals,policies=[self.base,policy],seed=3101,games=32,workers=1,objective='competitive')
        comp=report['development_comparison'][policy['name']]
        self.assertEqual(comp['reference'],self.base['name']);self.assertEqual(comp['delta'],0.)
    def test_full_game_disabled_identity(self):
        from batch_runner import run_technical_batch
        from deck_pilot import factories,versus
        common=dict(seed=8811,games=16,line_map={},agent_mode='strategic',keep_replay=False,collect_details=False,collect_outcomes=True)
        results=[]
        for p in (self.base,coordinated_policy(self.base,self.model)):
            r=run_technical_batch(varied(),deck('rival'),('water',),('water',),agent_factories=factories(versus(p,None)),**common)
            self.assertEqual(r['failed'],0);results.append(r['round_outcomes'])
        self.assertEqual(*results)
if __name__=='__main__':unittest.main()
