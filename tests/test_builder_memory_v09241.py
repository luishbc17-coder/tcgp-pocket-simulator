import unittest,json
from unittest.mock import patch
from deck_memory import empty,merge,read,proposals,from_diagnostic,finalists
from deck_checkpoint import export_checkpoint,restore_checkpoint
from deck_confirmation import confirmation
from deck_search import SearchPaused
import test_evolution_v0919 as e

class BuilderMemoryTests(unittest.TestCase):
    def data(self):
        get,core,base,opt,rivals=e.EvolutionTests().setup_data()
        return get,core,base,rivals
    def test_import_dedup_and_compatibility(self):
        _,_,base,_=self.data()
        d=dict(plan_key='consistency',cards=base,energy_types=['water'],diagnosis={'focus_ids':['focus']},screen={'wins':3,'games':8,'rivals':[{'name':'rival','wins':3,'played':8}]})
        m=read(json.dumps(d).encode());self.assertEqual(len(m['records']),1)
        self.assertEqual(merge(m,m['records']),m)
        self.assertEqual(proposals(m,{'focus':2},['water'],['focus'],'consistency')[0]['cards'],base)
        self.assertFalse(proposals(m,{'focus':2},['fire'],['focus'],'consistency'))
        self.assertFalse(proposals(m,{'focus':2,'g':1},['water'],['focus'],'consistency'))
        self.assertEqual(read(json.dumps(m).encode()),m)
        d['screen']['wins']=4
        with self.assertRaises(ValueError):read(json.dumps(d).encode())
    def test_confirmation_real_engine_resume(self):
        get,core,base,rivals=self.data();b=dict(base);b['c']=1;b['g']=1
        options=[dict(cards=base),dict(cards=b)];spec=['test',2];state={}
        args=(options,{'focus':2},['water'],['focus'],core,core,rivals)
        with patch('deck_confirmation._compiler',return_value=get):
            with self.assertRaises(SearchPaused):confirmation(*args,seed=123,maximum=128,workers=1,state=state,seconds=0)
            payload=export_checkpoint('confirmation',spec,state)
            restored=restore_checkpoint(payload,'confirmation',spec)
            with self.assertRaises(ValueError):restore_checkpoint(payload,'confirmation',['different'])
            tampered=json.loads(payload);tampered['blocks']['screens'][0][1]['wins']=0
            with self.assertRaises(ValueError):restore_checkpoint(json.dumps(tampered).encode(),'confirmation',spec)
            resumed=confirmation(*args,seed=123,maximum=128,workers=1,state=restored)
            full=confirmation(*args,seed=123,maximum=128,workers=1)
        self.assertEqual(resumed['stages'],full['stages']);self.assertEqual(resumed['records'],full['records'])
        self.assertEqual(full['new_games'],320);self.assertEqual(resumed['new_games'],288);self.assertEqual(resumed['cached_screens'],1)
        self.assertTrue(all(r['policy']=='strategic' for r in resumed['records']))
        self.assertEqual([s['seed'] for s in full['stages']],[123,1000123])
        self.assertEqual(len(merge(empty(),full['records'])['records']),4)
    def test_plan_history_and_portable_cache(self):
        from deck_plans import role_plan_options
        from battle_engine import Card
        get,core,base,rivals=self.data();orig=get
        extras={effect:Card(effect,effect,kind,effect=effect) for effect,kind in [('copycat','supporter'),('cyrus','supporter'),('sabrina','supporter'),('potion','item'),('leaf','supporter'),('giovanni','supporter')]}
        get=lambda cid:(extras[cid],'') if cid in extras else orig(cid)
        core=core+[dict(id=c.id,name=c.name) for c in extras.values()]
        d=dict(plan_key='consistency',cards=base,energy_types=['water'],diagnosis={'focus_ids':['focus']},screen={'wins':7,'games':8,'rivals':[{'name':'rival','wins':7,'played':8}]})
        m=read(json.dumps(d).encode());state={}
        kwargs=dict(screen_opponents=rivals,priority='rival',trials=16,seed=33,objective='competitive',search_mode='Rápido',workers=1,deck_memory=m)
        with patch('deck_plans._compiler',return_value=get):
            with self.assertRaises(SearchPaused):role_plan_options({'focus':2},['water'],core,core,search_state=state,seconds=0,**kwargs)
            restored=restore_checkpoint(export_checkpoint('plans',['same'],state),'plans',['same'])
            result=role_plan_options({'focus':2},['water'],core,core,search_state=restored,**kwargs)
            repeat=role_plan_options({'focus':2},['water'],core,core,search_state=restored,**kwargs)
        self.assertTrue(result)
        hist=[r for o in result for r in o['search']['trace'] if r.get('historical')]
        self.assertTrue(any(r['cards']==base and r['stage']=='triagem' for r in hist))
        self.assertTrue(all(r['cards']['focus']==2 for o in result for r in o['search']['trace']))
        self.assertEqual([o['screen'] for o in result],[o['screen'] for o in repeat]);self.assertEqual(repeat[-1]['search']['completed_games_this_run'],0)
        self.assertGreater(len(merge(m,[r for o in result for r in from_diagnostic(o)])['records']),1)

if __name__=='__main__':unittest.main()
