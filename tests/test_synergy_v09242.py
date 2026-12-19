import unittest,json
from unittest.mock import patch
from deck_synergy import experiment,propose,learn_swaps,swapped
from deck_pilot import versus,describe
from deck_memory import empty,merge,read,proposals
from deck_search import SearchPaused
from deck_checkpoint import export_checkpoint,restore_checkpoint
from self_play import entry
from training_agent import Profile
import test_evolution_v0919 as e

class SynergyTests(unittest.TestCase):
    def test_factorial_paired_and_resume(self):
        get,core,base,opt,rivals=e.EvolutionTests().setup_data()
        pilot=versus(entry('calibrada',Profile(energy=True,mobility=True).export()),None)
        self.assertNotEqual(describe(pilot)['id'],describe(versus(None,pilot['left']))['id'])
        kw=dict(seed=142,workers=2,pilot=pilot,games=32,objective='competitive')
        args=(base,[['cape','misty'],['speed','iono']],{'focus':2},['water'],['focus'],core,core,rivals)
        with patch('deck_synergy._compiler',return_value=get),patch('deck_search.resources',return_value={'worker_cap':2}):
            a=experiment(*args,**kw)
            state={}
            with self.assertRaises(SearchPaused):experiment(*args,**kw,state=state,seconds=0)
            recovered=restore_checkpoint(export_checkpoint('synergy',['same'],state),'synergy',['same'])
            b=experiment(*args,**kw,state=recovered)
            c=experiment(*args,**dict(kw,workers=1))
        self.assertEqual(a['rows'],b['rows']);self.assertEqual(a['rows'],c['rows'])
        self.assertEqual(a['new_games'],128);self.assertEqual(b['new_games'],64);self.assertEqual(b['cached_screens'],2)
        self.assertTrue(all(x['comparison']['paired'] for x in a['rows'][1:]))
        self.assertTrue(all(x['cards']['focus']==2 and sum(x['cards'].values())==20 for x in a['rows']))
        self.assertTrue(all(x['screen']['rivals'][0]['pilot_counts']['left'] and not x['screen']['rivals'][0]['pilot_counts']['right'] for x in a['rows']))
        self.assertAlmostEqual(a['interaction'],a['rows'][3]['screen']['rate']-a['rows'][1]['screen']['rate']-a['rows'][2]['screen']['rate']+a['rows'][0]['screen']['rate'])
        m=read(json.dumps(a).encode());self.assertEqual(len(m['records']),4);self.assertEqual(merge(m,a['records']),m)
        model=learn_swaps(m,get,describe(pilot)['id'],['water']);self.assertIn(('effect','giant_cape','misty'),model);self.assertEqual(model[('effect','giant_cape','misty')]['blocks'],1)
        print('Factorial:',[(x['arm'],x['screen']['wins']) for x in a['rows']], 'games',a['new_games'],'resumed',b['cached_screens'])
    def test_proposal_and_transfer(self):
        get,core,base,opt,rivals=e.EvolutionTests().setup_data()
        a=dict(cards=base,energy_types=['water'],focus_ids=['focus'],role=[],plan='consistency',stage='finalistas',seed=99,policy='strategic',context='ctx',wins=10,games=32,rivals=[dict(name='rival',wins=10,played=32)],selected=True)
        b=dict(a,cards=swapped(base,[('cape','misty')]),wins=24,stage='finalistas',rivals=[dict(name='rival',wins=24,played=32)])
        c=dict(b,stage='swap_experiment',plan='comparison')
        m=merge(empty(),[a,b,c]);prior=learn_swaps(m,get,'strategic',['water']);self.assertGreater(prior[('effect','giant_cape','misty')]['score'],0);self.assertEqual(learn_swaps(m,get,'different',['water']),{})
        with patch('deck_synergy._compiler',return_value=get):
            rows=propose(base,{'focus':2},['water'],['focus'],core,core,m)
            self.assertTrue(rows);self.assertEqual(rows[0]['change'],['cape','misty'])
            with self.assertRaises(ValueError):experiment(base,[['focus','misty']],{'focus':2},['water'],['focus'],core,core,rivals,seed=1,games=32)
        m=merge(empty(),[a,c]);self.assertTrue(any(x['cards']==c['cards'] for x in proposals(m,{'focus':2},['water'],['focus'],'consistency',policy='strategic')))

if __name__=='__main__':unittest.main()
