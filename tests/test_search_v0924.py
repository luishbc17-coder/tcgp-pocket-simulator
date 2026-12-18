import unittest
from unittest.mock import patch
from deck_search import SearchRunner,joint_packages,SearchPaused
from deck_lab import _structure,_screen
from deck_plans import role_plan_options
from action_learning import ActionPilot
import test_adaptive_v09232 as adaptive_tests
from action_adaptive import fit_adaptive
from training_agent import Profile
from self_play import entry
import test_evolution_v0919 as evolution_tests

class SearchTests(unittest.TestCase):
    def test_parallel_and_cache(self):
        get,core,base,opt,rivals=evolution_tests.EvolutionTests().setup_data();rs=[('rival',rivals[0]['cards'],('water',))]
        model=fit_adaptive(adaptive_tests.AdaptiveTests().labels());pilot=entry('learned',Profile(mobility=True,energy=True,trainer=True).export(),model)
        b=dict(base);b['c']-=1;b['g']=1
        expected=[_screen(c,('water',),rs,{},get,31,games_per_rival=4,focus_ids=('focus',),pilot_entry=pilot) for c in (base,b)]
        state={}
        with patch('deck_search.resources',return_value={'worker_cap':2}):
            with SearchRunner(('water',),rs,{},get,('focus',),pilot,workers=2,state=state) as runner:
                self.assertEqual(runner.many([base,b],31,4,'test'),expected)
                self.assertEqual(runner.games,8)
                self.assertEqual(runner.many([base,b],31,4,'test'),expected)
                self.assertEqual(runner.games,8);self.assertEqual(runner.reused,2)
                self.assertFalse(runner.errors)
    def test_joint_packages_preserve_pins(self):
        get,core,base,opt,rivals=evolution_tests.EvolutionTests().setup_data()
        a=dict(base);b=dict(base);b.pop('cape');b.pop('speed');b.update(misty=2,iono=2)
        out=joint_packages(a,b,{'focus':2},get,lambda c:_structure(c,('water',),get,{}, {'focus':2}))
        self.assertTrue(out)
        for c in out:
            self.assertEqual(c['focus'],2);self.assertEqual(sum(c.values()),20)
            self.assertEqual(sum(abs(c.get(k,0)-a.get(k,0)) for k in set(c)|set(a)),4)
    def test_progressive_real_engine(self):
        get,core,base,opt,rivals=evolution_tests.EvolutionTests().setup_data();state={};published=[]
        from battle_engine import Card
        extras={effect:Card(effect,effect,kind,effect=effect) for effect,kind in [('copycat','supporter'),('cyrus','supporter'),('sabrina','supporter'),('potion','item'),('leaf','supporter'),('giovanni','supporter')]}
        original=get
        get=lambda cid:(extras[cid],'') if cid in extras else original(cid)
        core=core+[dict(id=c.id,name=c.name) for c in extras.values()]
        with patch('deck_plans._compiler',return_value=get):
            with self.assertRaises(SearchPaused):
                role_plan_options({'focus':2},('water',),core,core,screen_opponents=rivals,priority='rival',trials=16,seed=31,objective='competitive',search_mode='Rápido',workers=1,search_state=state,seconds=0)
            self.assertTrue(state['opening'])
            options=role_plan_options({'focus':2},('water',),core,core,screen_opponents=rivals,priority='rival',trials=16,seed=31,objective='competitive',search_mode='Rápido',workers=1,search_state=state,publish=lambda x:published.append(x))
        self.assertTrue(options);self.assertEqual(len(published),len(options))
        for o in options:
            self.assertEqual(o['cards']['focus'],2);self.assertEqual(sum(o['cards'].values()),20)
            self.assertEqual(o['screen']['games_per_rival'],24)
            tr=o['search']['trace'];self.assertTrue(all(r['seed']==31 if r['stage']=='triagem' else r['seed']==1000031 for r in tr))
            self.assertLessEqual(sum(r['stage']=='finalistas' for r in tr),2)
        with patch('deck_plans._compiler',return_value=get):
            replay=role_plan_options({'focus':2},('water',),core,core,screen_opponents=rivals,priority='rival',trials=16,seed=31,objective='competitive',search_mode='Rápido',workers=1,search_state=state)
        self.assertEqual([x['cards'] for x in options],[x['cards'] for x in replay]);self.assertEqual([x['screen'] for x in options],[x['screen'] for x in replay]);self.assertEqual(replay[-1]['search']['completed_games_this_run'],0)
        print('Progressive plans:',len(options),'games:',options[-1]['search']['completed_games_this_run'],'cached repeat:',replay[-1]['search']['cached_screens'])

if __name__=='__main__':unittest.main()
