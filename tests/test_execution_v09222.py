import unittest
from action_learning import VERSION
from unittest.mock import patch
from time import monotonic
from action_execution import Store,Execution,Paused,resources,fingerprint
from action_lab import learn
from training_agent import Profile
from training_center import signature,parse_imports
from training_memory import compressed,read_json
from test_training_v09212 import fixtures
from test_action_learning_v0922 import example

class ExecutionTests(unittest.TestCase):
    def setup(self):
        ds,rosters=fixtures();p=Profile(mobility=True,energy=True,margin=16,damage_guard=0,trainer=True)
        a,b=map(signature,ds[:2]);labels=[example(i,'energy',deck=a,rival=b) for i in range(20)]
        m=dict(kind='pilot_training_memory',version='0.9.22.1',profile=p.export(),decks=ds[:2],situations=[],used_seed_blocks=[],evidence=[],champions=[],action_labels=labels)
        return ds,rosters,m
    def experiment(self,m,ds,rosters,execution=None,**kw):
        params=dict(seed=81,historical_cases=0,fresh_per_deck=16,games=8,explore=True,max_alternatives=2,repetitions=2,ablation=True,champion_rival=True,execution=execution);params.update(kw)
        with patch('action_lab.load_compiled_deck',side_effect=lambda x,g:rosters[x['name']]):
            return learn(m,ds[:2],ds[2:],[],**params)
    def compare(self,a,b):
        for k in ('audits','model','memory','case_status','exploration','model_status','total_games_attempted'):
            self.assertEqual(a[k],b[k],k)
        for stage in ('holdout','champion_holdout'):
            if a[stage] is None:self.assertIsNone(b[stage]);continue
            for k in ('comparisons','action_counts','action_counts_by_policy','completed','attempted','errors'):
                self.assertEqual(a[stage][k],b[stage][k],(stage,k))
            for mode in a[stage]['screens']:
                for r,s in zip(a[stage]['screens'][mode]['rivals'],b[stage]['screens'][mode]['rivals']):
                    self.assertEqual({k:v for k,v in r.items() if k!='elapsed_seconds'},{k:v for k,v in s.items() if k!='elapsed_seconds'})
    def test_checkpoint_pause_import_resume_equivalent(self):
        ds,rosters,m=self.setup();s=Store();restored=None
        try:
            start=monotonic();baseline=self.experiment(m,ds,rosters);base=monotonic()-start
            with self.assertRaises(Paused):self.experiment(m,ds,rosters,Execution(s,workers=1,max_chunks=1))
            self.assertEqual(s.stats()['chunks'],1)
            restored=Store.restore(s.export());s.delete()
            self.assertEqual(restored.stats()['chunks'],1)
            with self.assertRaises(Paused):self.experiment(m,ds,rosters,Execution(restored,workers=1,max_chunks=3))
            self.assertEqual(restored.stats()['chunks'],4)
            start=monotonic();parallel=self.experiment(m,ds,rosters,Execution(restored,workers=2));elapsed=monotonic()-start
            self.compare(baseline,parallel);self.assertEqual(parallel['memory']['version'],VERSION);self.assertEqual(parallel['execution']['workers'],min(2,resources()['worker_cap']))
            self.assertGreaterEqual(parallel['execution']['cached_chunks'],4)
            self.assertEqual(parse_imports([parallel['memory']])['action_package']['action_model'],parallel['model'])
            print('Resume equivalence: baseline',round(base,3),'s; final slice',round(elapsed,3),'s; tasks',restored.stats(),'games',parallel['total_games_attempted'])
        finally:
            s.delete()
            if restored:restored.delete()
    def test_mismatch_blocks_resume(self):
        ds,rosters,m=self.setup();s=Store()
        try:
            with self.assertRaises(Paused):self.experiment(m,ds,rosters,Execution(s,max_chunks=1))
            for alt,kw in [(dict(m,evidence=[{'changed':True}]),{}),(m,{'seed':82}),(m,{'games':12})]:
                with self.assertRaisesRegex(ValueError,'Checkpoint incompatível'):self.experiment(alt,ds,rosters,Execution(s),**kw)
            self.assertEqual(s.stats()['chunks'],1)
        finally:s.delete()
    def test_streamed_memory_roundtrip(self):
        _,_,m=self.setup();self.assertEqual(read_json(compressed(m)),m);self.assertEqual(fingerprint(m),fingerprint(read_json(compressed(m))))
    def test_parallel_batches_preserve_offsets(self):
        ds,rosters,m=self.setup();s=Store()
        try:
            a=self.experiment(m,ds,rosters,games=68,ablation=False,champion_rival=False,fresh_per_deck=4)
            b=self.experiment(m,ds,rosters,Execution(s,workers=2),games=68,ablation=False,champion_rival=False,fresh_per_deck=4)
            self.compare(a,b);self.assertEqual(b['holdout']['completed'],408)
        finally:s.delete()

if __name__=='__main__':unittest.main()
