import unittest
from dataclasses import replace
from battle_engine import Battle,Card,Attack,InPlay
from test_ablation_v09211 import varied
from test_match_diagnostics import deck
from deck_pilot import planner_from_adaptive,factories,versus,describe
from self_play import entry,make_agent,policy_id
from training_agent import Profile
from action_adaptive import fit_adaptive
from opening_model import FEATURES as OPEN_FEATURES
from turn_combo import fast_draw_policy
from development_model import integrated_policy
from archetype_strategy import (ARMS,GROUPS,archetype,strategy_family,profile_overlay,
    strategy_policy,assessment,select,calibrate,index_runs)
from batch_runner import run_technical_batch

class StrategyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        planner=planner_from_adaptive(entry('base',Profile(energy=True,mobility=True).export(),fit_adaptive([])))
        opening=dict(schema=1,features=list(OPEN_FEATURES),weights=[.01]*len(OPEN_FEATURES),cutoff=.01,reference_id=policy_id(fast_draw_policy(planner)))
        cls.base=integrated_policy(planner,opening)
    def test_functional_category_and_flags(self):
        a=Card('a','A','pokemon',hp=100,points=2,ability='snowy_terrain')
        self.assertEqual(archetype([a,a]),'control')
        self.assertEqual(archetype([replace(a,name='Other'),a]),'control')
        base=Profile(energy=True,mobility=True,trainer=False)
        for arm in ARMS:
            q=profile_overlay(base,arm)
            self.assertEqual((q.energy,q.mobility,q.trainer),(base.energy,base.mobility,base.trainer))
        self.assertEqual(base,Profile(energy=True,mobility=True,trainer=False))
    def data(self,positive,seed):
        out=[]
        for d in range(3):
            for arm in ARMS:
                outcomes=['right']*192 if arm!='pressure' or positive else ['right']*192
                if arm=='pressure' and positive:outcomes=['left']*100+['right']*92
                if not positive and arm=='base':outcomes=['left']*80+['right']*112
                out.append(dict(deck=d,rival=10,kind=arm,results=outcomes,games=192,seed=seed+1000*d))
        return out
    def test_selection_calibration_and_reject_wrong_seed(self):
        meta={d:dict(group='control',family='f'+str(d)) for d in range(3)}
        a=select(self.data(True,1234),meta,policy_id(self.base))
        self.assertEqual(a['groups']['control']['selected'],'pressure')
        self.assertIsNone(a['groups']['control']['approved'])
        good=calibrate(a,self.data(True,8000),meta)
        self.assertEqual(good['groups']['control']['approved'],'pressure')
        bad=calibrate(a,self.data(False,9000),meta)
        self.assertIsNone(bad['groups']['control']['approved'])
        self.assertEqual(a['groups']['control']['selected'],bad['groups']['control']['selected'])
        x=self.data(True,1234);x[1]['seed']+=1
        with self.assertRaises(ValueError):index_runs(x)
    def test_new_family_fallback(self):
        cards=varied();zone=('water',);g=archetype(cards);f=strategy_family(cards,zone)
        m=dict(schema=1,reference_id=policy_id(self.base),groups={k:dict(selected='base',approved=None) for k in GROUPS},families={})
        self.assertEqual(assessment(m,cards,zone,True)[0],'base')
        m['groups'][g]=dict(selected='pressure',approved='pressure')
        self.assertEqual(assessment(m,cards,zone,True),('pressure',g,'archetype'))
        m['families'][f]=dict(selected='base',approved='base',veto=True)
        self.assertEqual(assessment(m,cards,zone,True)[0],'base')
        p=strategy_policy(self.base,'strict',m)
        self.assertEqual(describe(p)['archetype_strategy_reference'],policy_id(self.base))
        with self.assertRaises(ValueError):strategy_policy(self.base,'strict',dict(m,reference_id='wrong'))
    def test_develop_preserves_attack_and_legal_target(self):
        a=make_agent({},strategy_policy(self.base,'develop'));a.arm='develop'
        b=Battle(varied(),deck('rival'),seed=14,force_first=0);b.current=0;b.turn=4;b._in_turn=True
        p,f=b.players
        p.active=InPlay(Card('a','A','pokemon',hp=100,points=1,element='water',attacks=(Attack('Hit',('water',),40),)),energy=['water'])
        p.bench=[InPlay(Card('z','Z','pokemon',hp=100,points=1,element='water',attacks=(Attack('Hit',('water','water'),90),)))]
        f.active=InPlay(Card('f','F','pokemon',hp=120,points=1,element='water',attacks=(Attack('Hit',('water',),20),)))
        p.zone_energy='water';p.energy_used=False;f.bench=[]
        self.assertIs(a._coordinate_action(b,'energy',p.active),p.bench[0])
        f.active.damage=90
        self.assertIs(a._coordinate_action(b,'energy',p.active),p.active)
        f.active.damage=0;p.energy_used=True
        self.assertIs(a._coordinate_action(b,'energy',p.active),p.active)
    def test_actual_base_identity_and_profiles(self):
        common=dict(games=16,seed=42000000,keep_replay=False,collect_details=False,collect_outcomes=True,agent_mode='strategic')
        def run(p):
            r=run_technical_batch(varied(),deck('rival'),('water',),('water',),agent_factories=factories(versus(p,None)),**common)
            self.assertEqual(r['failed'],0,r['errors']);return r
        ref=run(self.base);base=run(strategy_policy(self.base,'base'))
        self.assertEqual(ref['round_outcomes'],base['round_outcomes'])
        for arm in ARMS[1:]:
            x=run(strategy_policy(self.base,arm));self.assertEqual(x['pilot_counts']['left']['archetype_arm_'+arm+'_games'],16)
    def test_reference_paired_comparison(self):
        from unittest.mock import patch
        from test_evolution_v0919 import EvolutionTests
        from sequence_benchmark import benchmark
        get,core,cards,opt,rivals=EvolutionTests().setup_data()
        p=strategy_policy(self.base,'base')
        with patch('sequence_benchmark._compiler',return_value=get):
            r=benchmark(cards,{'focus':2},['water'],['focus'],core,core,rivals,policies=[self.base,p],seed=3101,games=32,workers=1,objective='competitive')
        c=r['development_comparison'][p['name']]
        self.assertEqual(c['reference'],self.base['name']);self.assertEqual(c['delta'],0.)
if __name__=='__main__':unittest.main()
