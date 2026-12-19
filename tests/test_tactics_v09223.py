import unittest
from action_learning import VERSION
from unittest.mock import patch
from collections import Counter
from battle_audit import AuditedBattle
from battle_engine import Card, InPlay
from action_tactics import tactic_options,execute_tactic,tactic_vector,TACTIC_FEATURES
from action_explore import collect_active,fit_active,ExplorationPilot,preference
from action_lab import learn,directed_bucket,historical_models,read_memory
from action_learning import fit
from action_execution import Store,Execution,Paused
from training_agent import Profile,TrainingPilot
from training_center import signature
from test_match_diagnostics import deck
from test_ablation_v09211 import varied
from test_training_v09212 import fixtures

class TacticsTests(unittest.TestCase):
    def setUp(self):self.profile=Profile(mobility=True,energy=True,trainer=True,margin=32,damage_guard=.8)
    def test_legal_targets_and_projection(self):
        b=AuditedBattle(deck('a'),deck('b'),seed=7,force_first=0);b.begin_turn();p,q=b.players
        p.active.damage=20;p.active.energy=['water'];q.bench=[InPlay(q.active.card,damage=10)]
        p.hand=[Card('m','Misty','supporter',effect='misty'),Card('c','Cyrus','supporter',effect='cyrus'),Card('s','Sabrina','supporter',effect='sabrina'),Card('p','Potion','item',effect='potion'),Card('g','Giant Cape','tool',effect='giant_cape'),Card('i','Irida','supporter',effect='irida')]
        opts=tactic_options(b,p);self.assertIn((1,1),opts);self.assertIn((2,-1),opts);self.assertIn((3,0),opts);self.assertIn((4,0),opts);self.assertIn((5,0),opts)
        ai=TrainingPilot({},self.profile,record=False);rng=b.rng.getstate();hand=list(p.hand)
        for x in [None,*opts]:self.assertEqual(len(tactic_vector(ai,b,p,x)),len(TACTIC_FEATURES))
        self.assertEqual(b.rng.getstate(),rng);self.assertEqual(p.hand,hand);self.assertEqual(p.active.damage,20)
        # execute real legal potion, then tool; trainer lock prevents any action
        execute_tactic(b,p,(3,0));self.assertEqual(p.active.damage,0)
        execute_tactic(b,p,(3,0));self.assertEqual(p.active.tool.effect,'giant_cape')
        p.trainer_locked=True;self.assertEqual(tactic_options(b,p),[])
    def test_control_acceleration_and_learned_tool(self):
        for effect in ('misty','cyrus','sabrina','irida','center_lady'):
            b=AuditedBattle(deck('a'),deck('b'),seed=7,force_first=0);b.begin_turn();p,q=b.players
            p.active.damage=20;p.active.energy=['water'];q.bench=[InPlay(q.active.card,damage=10)]
            p.hand=[Card('test',effect,'supporter',effect=effect)]
            opts=tactic_options(b,p);self.assertTrue(opts,effect)
            execute_tactic(b,p,opts[0]);self.assertTrue(p.supporter_used);self.assertEqual(len(p.hand),0)
            if effect in ('cyrus','sabrina'):self.assertEqual(q.active.damage,10)
            if effect in ('irida','center_lady'):self.assertEqual(p.active.damage,0)
        b=AuditedBattle(deck('a'),deck('b'),seed=7,force_first=0);b.begin_turn();p=b.players[0]
        p.hand=[Card('g','Giant Cape','tool',effect='giant_cape')]
        m=fit_active([],directed=True);m['heads']['tactic'].update(n=20,threshold=.65,weights=[0.]*5+[10.]+[0.]*18)
        ai=ExplorationPilot({},self.profile,m);ai._early_tactic(b)
        self.assertEqual(p.active.tool.effect,'giant_cape');self.assertEqual(ai.action_counts['tactic_overrides'],1)
    def test_directed_tool_branches(self):
        a=varied();a[-2:]=[Card('cape','Giant Cape','tool',effect='giant_cape')]*2;b=deck('b',('water',),40)
        rows=[collect_active(a,b,('water',),('water',),{},81,i,self.profile,kind_filter='tactic:tool',max_alternatives=2,repetitions=2) for i in range(24)]
        self.assertNotIn('error',[x['status'] for x in rows],rows)
        verified=[x for x in rows if x['status']=='verified'];self.assertTrue(verified)
        self.assertTrue(all(c['decision']=='tactic' and c['verified'] and 'Giant Cape' in c['alternative'] for x in verified for c in x['branches']))
        self.assertTrue(all(x['runs_attempted']<=6 for x in rows))
        print('Targeted tool:',Counter(x['status'] for x in rows),'branches',sum(len(x['branches']) for x in rows),'labels',sum(preference(c) is not None for x in rows for c in x['branches']))
    def test_bucket_matches_deck_and_archive(self):
        a=deck('a');self.assertNotIn('tactic:misty',[directed_bucket(a,i) for i in range(30)])
        a[-2:]=[Card('m','Misty','supporter',effect='misty')]*2
        self.assertIn('tactic:misty',[directed_bucket(a,i) for i in range(30)])
        old=fit([]);entry=dict(model=old,profile=self.profile.export(),status='inconclusive')
        self.assertEqual(len(historical_models(dict(profile=self.profile.export(),action_model=old,action_model_archive=[entry]))),1)
    def test_directed_integrated_parallel_resume(self):
        ds,rosters=fixtures();rosters['A'][-2:]=[Card('cape','Giant Cape','tool',effect='giant_cape')]*2;ds[0]['cards']=dict(Counter(c.id for c in rosters['A']))
        old=fit([]);m=dict(kind='pilot_training_memory',version='0.9.22.2',profile=self.profile.export(),decks=ds[:2],situations=[],used_seed_blocks=[],champions=[],action_labels=[],action_model=old,action_model_profile=self.profile.export())
        args=dict(seed=81,historical_cases=0,fresh_per_deck=12,games=8,explore=True,directed=True,compare_history=True,ablation=True,champion_rival=True,repetitions=2)
        s=Store();restored=None
        try:
            with patch('action_lab.load_compiled_deck',side_effect=lambda x,g:rosters[x['name']]):
                with self.assertRaises(Paused):learn(m,ds[:2],ds[2:],[],**args,execution=Execution(s,max_chunks=1))
                restored=Store.restore(s.export());r=learn(m,ds[:2],ds[2:],[],**args,execution=Execution(restored,workers=2))
            self.assertIn('tactic',r['model']['heads']);self.assertIn('historical_1',r['holdout']['screens']);self.assertIn('tactic_only',r['holdout']['screens']);self.assertEqual(r['holdout']['completed'],128);self.assertEqual(r['champion_holdout']['completed'],128)
            self.assertTrue(r['holdout']['reused_policy_games']);self.assertLess(r['holdout']['attempted'],r['holdout']['logical_attempted']);self.assertNotIn('error',r['case_status']);self.assertFalse(r['holdout']['errors']);self.assertFalse(r['champion_holdout']['errors']);self.assertLessEqual(r['total_games_attempted'],r['max_games']);self.assertEqual(read_memory(r['memory'])['version'],VERSION)
            self.assertEqual(r['memory']['action_model_archive'][0]['model'],old)
            print('Directed integrated:',r['case_status'],r['exploration']['requested_buckets'],'games',r['total_games_attempted'])
        finally:
            s.delete()
            if restored:restored.delete()
if __name__=='__main__':unittest.main()
