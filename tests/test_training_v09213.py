import json
import unittest
from dataclasses import replace
from unittest.mock import patch
from battle_engine import Card,Attack,InPlay
from battle_audit import AuditedBattle
from batch_runner import run_technical_batch
from training_agent import Profile, TrainingPilot, effective_key
from training_center import parse_imports,train,_pairs,_guided_profile
from training_memory import BalancedMemory,compressed,read_json
from training_counterfactual import replay_preference
from test_training_v09212 import fixtures
from test_ablation_v09211 import varied
from test_match_diagnostics import deck

def record(i,g,n=2):
    return dict(id=str(i),state={},alternatives=[{}]*n,alternatives_total=n,session='test',generation=g,deck='a',decision='retreat')

class MemoryAndTrainerTests(unittest.TestCase):
    def test_full_memory_does_not_exclude_later_generations(self):
        m=BalancedMemory(12,[record(i,1,1) for i in range(100)])
        for i in range(100,200):m.add(record(i,2))
        for i in range(200,300):m.add(record(i,3))
        self.assertEqual(len(m),12);self.assertEqual(set(s['generation'] for s in m.values()),{1,2,3})
        self.assertGreater(m.evicted,0);self.assertLessEqual(max(m.summary()['by_session_generation'].values()),5)
        self.assertEqual(m.summary()['multi_option'],8)
    def test_multi_option_replaces_low_priority_in_same_group(self):
        m=BalancedMemory(10,[record(i,1,1) for i in range(10)])
        for i in range(10,20):m.add(record(i,1))
        self.assertEqual(m.summary()['multi_option'],10)
        m.add(record(10,1));self.assertEqual(len(m),10)
    def test_old_profiles_and_compression(self):
        a=Profile(mobility=False,energy=True,energy_margin=48);b=Profile(energy=True)
        def mem(p,g):
            data=p.export();[data.pop(k) for k in ('trainer','copycat_margin','heal_priority')]
            return dict(kind='pilot_training_memory',version='0.9.21.2',profile=data,validation_status='inconclusive',decks=[],used_seed_blocks=[[g,g+10]],situations=[dict(record(g,g),seed=g)],evidence=[])
        x,y=mem(a,20),mem(b,50)
        imp=parse_imports([read_json(compressed(x)),y,x]);self.assertEqual(len(imp['champions']),2);self.assertEqual(len(imp['situations']),2)
        self.assertEqual(imp['profiles'][:2],[a,b]);self.assertEqual(imp['seed_blocks'],[(20,30),(50,60)])
    def test_semantic_keys_and_rotation(self):
        p=Profile(mobility=False,energy=True);self.assertEqual(effective_key(p),effective_key(replace(p,margin=90,damage_guard=0.)))
        self.assertNotEqual(effective_key(p),effective_key(replace(p,energy_margin=90)))
        self.assertNotEqual(effective_key(p),effective_key(replace(p,trainer=True)))
        self.assertEqual(len(set(pair for g in range(3) for pair in _pairs(list('ABCD'),g))),12)
    def battle(self):
        b=AuditedBattle(deck('a'),deck('b'),seed=7,force_first=0);b.begin_turn();p,q=b.players
        p.active=InPlay(Card('aX','Active','pokemon',hp=80,element='water',attacks=(Attack('Hit',('water',),50),)),energy=['water'])
        q.active=InPlay(Card('bX','Enemy','pokemon',hp=120,element='water',attacks=(Attack('Hit',('water',),50),)),energy=['water'])
        return b,p,q
    def test_copycat_choice_and_lock(self):
        b,p,q=self.battle();r=Card('r','Research','supporter',effect='research');c=Card('c','Copycat','supporter',effect='copycat')
        p.hand=[r,c];q.hand=[Card(str(i),f'Card{i}','item') for i in range(7)];ai=TrainingPilot(profile=Profile(mobility=False,trainer=True))
        ai._budding_expeditioner_when_useful(b);self.assertTrue(p.supporter_used);self.assertEqual(len(p.hand),7);self.assertEqual(ai.training_records[-1]['chosen'],'Copycat')
        b,p,q=self.battle();p.hand=[r,c];p.trainer_locked=True;ai._budding_expeditioner_when_useful(b);self.assertFalse(p.supporter_used)
    def test_irida_preserves_survival(self):
        b,p,q=self.battle();p.active.damage=50;p.hand=[Card('i','Irida','supporter',effect='irida')]
        ai=TrainingPilot(profile=Profile(mobility=False,trainer=True));ai._budding_expeditioner_when_useful(b)
        self.assertTrue(p.supporter_used);self.assertEqual(p.active.damage,10)
    def test_cyrus_finish_precedes_draw(self):
        b,p,q=self.battle();p.points=2;q.bench=[InPlay(Card('bY','Target','pokemon',hp=80,points=1,element='water'),damage=40)]
        p.hand=[Card('c','Cyrus','supporter',effect='cyrus'),Card('r','Research','supporter',effect='research')]
        ai=TrainingPilot(profile=Profile(mobility=False,trainer=True));ai._budding_expeditioner_when_useful(b)
        self.assertTrue(p.supporter_used);self.assertEqual(q.active.card.id,'bY')
    def test_elegant_cape_active_threshold(self):
        b,p,q=self.battle();p.active.card=replace(p.active.card,stage=1);p.active.damage=40
        p.bench=[InPlay(Card('big','Mega','pokemon',hp=180,stage=1,points=3,element='water'))]
        p.hand=[Card('cape','Elegant Cape','tool',effect='elegant_cape')]
        ai=TrainingPilot(profile=Profile(mobility=False,trainer=True));ai._elegant_cape_when_useful(b)
        self.assertEqual(p.active.tool.effect,'elegant_cape');self.assertIsNone(p.bench[0].tool)
    def test_preference_replay_matches_normal_batch(self):
        a,b=varied(),deck('b',('water',),60);p=Profile(mobility=True,energy=True,energy_margin=0,margin=16,damage_guard=0.)
        x=run_technical_batch(a,b,('water',),('water',),games=16,seed=81,keep_replay=False,collect_details=False,collect_outcomes=True,agent_factories=(lambda l:TrainingPilot(l,p,record=False),None),agent_modes=('strategic','strategic'))
        found=[]
        for k in range(16):
            cf=replay_preference(a,b,('water',),('water',),{},81,k,p)
            self.assertNotEqual(cf['status'],'error',cf)
            self.assertEqual(cf['actual'],x['round_outcomes'][k]);self.assertLessEqual(cf['runs_attempted'],2)
            if cf['status']=='verified':found.append(cf);self.assertTrue(cf['verified']);self.assertNotIn('_snapshot',cf)
        self.assertTrue(found);json.dumps(found)
    def test_guided_mutation(self):
        p=Profile(energy=True)
        q=_guided_profile(p,[dict(status='verified',decision='retreat',actual='right',counterfactual='left',chosen_index=1,alternative_index=None)])
        self.assertGreater(q.margin,p.margin)
    def test_training_memory_retains_multiple_generations(self):
        ds,rosters=fixtures()
        with patch('training_center.load_compiled_deck',side_effect=lambda d,g:rosters[d['name']]):
            r=train(ds[:2],ds[2:],[],games=8,generations=3,seed=81,situation_limit=24,audit_cases=2)
        self.assertEqual(r['completed'],224,r['errors']);self.assertEqual(r['situations_saved'],24)
        self.assertEqual(set(s['generation'] for s in r['memory']['situations']),{1,2,3});self.assertLessEqual(r['counterfactual_games_attempted'],12)
        self.assertTrue(all(s['seed']<r['holdout']['seed'] for s in r['memory']['situations']))
        self.assertTrue(any(c['profile']['trainer'] for g in r['generations'] for c in g['candidates']))
        self.assertTrue(r['memory']['champions']);self.assertEqual(len(read_json(compressed(r['memory']))['situations']),24)
        print('Balanced training synthetic:',r['completed'],r['memory_summary'],r['counterfactual_games_attempted'])
