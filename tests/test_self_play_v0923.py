import unittest
from action_learning import VERSION
from unittest.mock import patch
from collections import Counter
from action_explore import collect_active, fit_active, preference
from action_lab import learn,read_memory
from action_execution import Store, Execution, Paused
from action_learning import fit
from self_play import entry,make_agent,league,assign,policy_id
from training_agent import Profile
from training_center import signature,parse_imports
from batch_runner import run_technical_batch
from test_training_v09212 import fixtures
from test_ablation_v09211 import varied
from test_match_diagnostics import deck
from test_action_learning_v0922 import example

class SelfPlayTests(unittest.TestCase):
    def setUp(self):
        self.p=Profile(mobility=True,energy=True,trainer=True,margin=16,damage_guard=0)
        self.model=fit_active([],directed=True)
        self.model['heads']['energy'].update(n=20,threshold=.65,weights=[-10.]+[0.]*23)
        self.pe=entry('learned',self.p.export(),self.model)
        self.re=entry('rival',self.p.export(),fit([]))
    def test_exact_frozen_policies_and_branch(self):
        a,b=varied(),deck('b',('water',),40)
        base=run_technical_batch(a,b,('water',),('water',),line_map={},games=24,seed=81,keep_replay=False,collect_details=False,collect_outcomes=True,agent_modes=('strategic','strategic'),agent_factories=(lambda l:make_agent(l,self.pe),lambda l:make_agent(l,self.re)))
        rows=[collect_active(a,b,('water',),('water',),{},81,i,self.p,kind_filter='energy',pilot_entry=self.pe,rival_entry=self.re,max_alternatives=2,repetitions=2) for i in range(24)]
        self.assertNotIn('error',[x['status'] for x in rows],rows)
        self.assertEqual([x['actual'] for x in rows],base['round_outcomes'])
        self.assertTrue(any(x['baseline_action_counts'].get('energy_overrides',0) for x in rows))
        self.assertTrue(any(b['chosen_by_learned_override'] for x in rows for b in x['branches']))
        self.assertTrue(all(x['runs_attempted']<=6 for x in rows))
        print('Self-play replay:',Counter(x['status'] for x in rows),'branches',sum(len(x['branches']) for x in rows),'labels',sum(preference(b) is not None for x in rows for b in x['branches']))
    def test_league_assignment(self):
        roster=league(self.p.export(),[dict(model=self.model,profile=self.p.export()),dict(model=self.re['model'],profile=self.p.export())]);self.assertEqual(len(roster),4)
        pairs=[assign(roster,d,g) for d in range(8) for g in range(16)]
        self.assertTrue(all(a['model'] is not None for a,b in pairs));self.assertTrue(any(b['model'] is not None for a,b in pairs));self.assertTrue(any(b['profile'] is None for a,b in pairs))
    def test_generations_checkpoint_and_memory(self):
        ds,rosters=fixtures();a,b,c,d=map(signature,ds)
        old=[example(i,'energy',deck=a,rival=b) for i in range(20)];external=example(990,'energy',deck='other',rival='other2');held=example(991,'energy',deck=c,rival=b)
        old += [external,held]
        m=dict(kind='pilot_training_memory',version='0.9.22.3',profile=self.p.export(),decks=ds[:2],situations=[],used_seed_blocks=[],evidence=[],champions=[],action_labels=old,action_model=self.model,action_model_profile=self.p.export())
        args=dict(seed=81,historical_cases=0,fresh_per_deck=16,games=8,explore=True,directed=True,compare_history=True,self_play_generations=2,champion_rival=False,repetitions=1)
        store=Store();restored=None
        try:
            with patch('action_lab.load_compiled_deck',side_effect=lambda x,g:rosters[x['name']]):
                baseline=learn(m,ds[:2],ds[2:],[],**args)
                with self.assertRaises(Paused):learn(m,ds[:2],ds[2:],[],**args,execution=Execution(store,max_chunks=2))
                restored=Store.restore(store.export());r=learn(m,ds[:2],ds[2:],[],**args,execution=Execution(restored,workers=2))
            for k in ('memory','audits','model','self_play','total_games_attempted'):self.assertEqual(r[k],baseline[k],k)
            g=r['self_play']['generations'];self.assertEqual(len(g),2);self.assertEqual(sum(x['cases'] for x in g),32);self.assertIn('geração_1',[e['name'] for e in g[1]['policies']]);self.assertTrue(any(x['pilot_policy']=='geração_1' for x in r['audits']));self.assertNotIn('error',r['case_status']);self.assertFalse(r['holdout']['errors']);self.assertEqual(r['prior_labels_eligible'],21);self.assertTrue(all(x in r['memory']['action_labels'] for x in old));self.assertLessEqual(r['total_games_attempted'],r['max_games']);self.assertEqual(read_memory(r['memory'])['version'],VERSION);self.assertEqual(len(r['historical_models']),2);self.assertGreaterEqual(r['execution']['cached_chunks'],2)
            print('Self-play generations:',[(x['generation'],x['cases'],x['new_labels'],x['baseline_action_counts']) for x in g],'total games',r['total_games_attempted'])
        finally:
            store.delete()
            if restored:restored.delete()
if __name__=='__main__':unittest.main()
