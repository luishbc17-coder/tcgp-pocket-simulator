import unittest
from action_learning import VERSION
from collections import Counter
from dataclasses import replace
from unittest.mock import patch
from battle_audit import AuditedBattle
from action_uncertainty import sample_future,blockers
from action_explore import collect_active,fit_active,grouped,preference
from action_lab import learn,read_memory
from action_execution import Store,Execution,Paused
from self_play import entry,policy_id
from training_agent import Profile
from training_center import signature
from test_ablation_v09211 import varied
from test_match_diagnostics import deck
from test_training_v09212 import fixtures
from test_action_learning_v0922 import example

class RobustSelfPlayTests(unittest.TestCase):
    def test_future_sampling_keeps_multiset_and_hands(self):
        a,b=varied(),deck('B');x=AuditedBattle(a,b,seed=72);y=AuditedBattle(a,b,seed=72)
        old=[(list(p.hand),list(p.deck),p.zone_next) for p in x.players]
        self.assertEqual(blockers(x),[])
        self.assertEqual(sample_future(x,99,True),('draw_order',[]));sample_future(y,99,True)
        self.assertEqual(x.players,y.players);self.assertEqual(x.rng.getstate(),y.rng.getstate())
        self.assertTrue(any(p.deck!=d for p,(_,d,_) in zip(x.players,old)))
        for p,(h,d,z) in zip(x.players,old):
            self.assertEqual(p.hand,h);self.assertEqual(Counter(p.deck),Counter(d));self.assertEqual(p.zone_next,z)
        a=list(a);a[-1]=replace(a[-1],effect='pokedex',name='Pokedex')
        b=AuditedBattle(a,deck('B'),seed=72);before=[list(p.deck) for p in b.players]
        mode,bad=sample_future(b,99,True);self.assertEqual(mode,'rng_only');self.assertIn('trainer:pokedex',bad);self.assertEqual(before,[p.deck for p in b.players])
    def test_focus_overrides_and_four_continuities(self):
        p=Profile(mobility=True,energy=True,trainer=True,margin=16,damage_guard=0)
        m=fit_active([],directed=True);m['heads']['energy'].update(n=20,threshold=.65,weights=[-10.]+[0.]*23)
        pe=entry('learned',p.export(),m);a,b=varied(),deck('B')
        kwargs=dict(kind_filter='supporter',max_alternatives=2,repetitions=4,pilot_entry=pe,rival_entry=pe,review=True,resample=True)
        rows=[collect_active(a,b,('water',),('water',),{},81,i,p,**kwargs) for i in range(24)]
        self.assertNotIn('error',[x['status'] for x in rows],rows)
        selected=[r for r in rows if r.get('review_selected')];self.assertTrue(selected)
        self.assertTrue(all(r['decision']=='energy' for r in selected));self.assertTrue(any(r['branches'][0]['alternative_index']==r['branches'][0]['calibrated_index'] for r in selected))
        branches=[br for r in rows for br in r['branches']]
        self.assertTrue(all(len(br['continuations'])==4 and sum(br['paired_support'][k] for k in ('chosen','alternative','equal'))==4 for br in branches))
        self.assertTrue(any(c['mode']=='draw_order' for br in branches for c in br['continuations']));self.assertTrue(all(r['runs_attempted']<=12 for r in rows))
        self.assertEqual(rows[0],collect_active(a,b,('water',),('water',),{},81,0,p,**kwargs))
        print('Focused review:',len(selected),'of 24; branches',len(branches),'labels',sum(preference(br) is not None for br in branches),'draw_order scenarios',sum(c['mode']=='draw_order' for br in branches for c in br['continuations']))
    def test_reliability_weight_and_old_labels(self):
        x=example(1,'energy');x.update(actual='left',counterfactual='right')
        x['continuations']=[dict(actual='left',counterfactual='right')]*4
        key=next(iter(grouped([x],'energy')));self.assertAlmostEqual(grouped([x],'energy',True)[key][0][1],4/6)
        old=dict(x);old.pop('continuations');self.assertIsNotNone(preference(old));self.assertAlmostEqual(grouped([old],'energy',True)[key][0][1],1/3)
        self.assertEqual(fit_active([x,old],robust=True)['reliability_weighting'],'paired_delta_n_over_n_plus_2')
    def test_integrated_selection_checkpoint(self):
        ds,rosters=fixtures();a,b,c,d=map(signature,ds)
        p=Profile(mobility=True,energy=True,trainer=True,margin=16,damage_guard=0);m=fit_active([],directed=True)
        prior=[example(i,'energy',deck=a,rival=b) for i in range(20)]
        memory=dict(kind='pilot_training_memory',version='0.9.23',profile=p.export(),decks=ds[:2],situations=[],used_seed_blocks=[],evidence=[],champions=[],action_labels=prior,action_model=m,action_model_profile=p.export())
        opts=dict(seed=81,historical_cases=0,fresh_per_deck=16,games=4,explore=True,directed=True,compare_history=True,self_play_generations=2,champion_rival=False,repetitions=4,review_mode=True,resample_hidden=True,selection_games=16)
        store=Store();restored=None
        try:
            with patch('action_lab.load_compiled_deck',side_effect=lambda x,g:rosters[x['name']]):
                normal=learn(memory,ds[:2],ds[2:],[],**opts)
                with self.assertRaises(Paused):learn(memory,ds[:2],ds[2:],[],**opts,execution=Execution(store,max_chunks=4))
                restored=Store.restore(store.export());r=learn(memory,ds[:2],ds[2:],[],**opts,execution=Execution(restored,workers=2))
            for k in ('model','memory','self_play','audits','total_games_attempted','selection_games_attempted'):self.assertEqual(normal[k],r[k],k)
            self.assertEqual(r['selection_games_attempted'],128);self.assertEqual(r['execution']['by_stage']['selection'],8);self.assertLessEqual(r['total_games_attempted'],r['max_games']);self.assertNotIn('error',r['case_status']);self.assertFalse(r['holdout']['errors'])
            sel=r['self_play']['selection'][0];self.assertFalse(sel['errors']);self.assertEqual(sel['accepted'],sel['comparison']['lower']>0);self.assertIn(sel['selected'],[p['id'] for p in r['self_play']['generations'][1]['policies']]);self.assertTrue(all(x in r['memory']['action_labels'] for x in prior));self.assertEqual(read_memory(r['memory'])['version'],VERSION)
            self.assertTrue(any(x[0]==300081 for x in r['memory']['used_seed_blocks']));self.assertTrue(any(x[0]==100081 for x in r['memory']['used_seed_blocks']))
            print('Integrated robust self-play:',r['total_games_attempted'],'games;',r['selection_games_attempted'],'selection; anchor',sel['selected_name'],'cached',r['execution']['cached_chunks'])
        finally:
            store.delete()
            if restored:restored.delete()

if __name__=='__main__':unittest.main()
