import inspect,unittest
from concurrent.futures import ThreadPoolExecutor
from test_teacher350 import TestEngine
from test_tactics330 import Prior,snapshot
from test_rolling399 import ThreeTurns
from tools.rolling399 import Rolling,run_rolling
from tools.checkpoint469 import CheckpointRolling,run_checkpoint_rolling
from ismcts_rolling_trial import run_rolling_trial
from checkpoint_trial_backend import run_checkpoint_trial

def args(seed):return (Prior,ThreeTurns,([],[]),((),()),{},seed,0,TestEngine,snapshot)
def ignore_time(r,key):return {k:v for k,v in r.items() if k!=key}

class TestCheckpoint469(unittest.TestCase):
    def test_frozen_policy_source(self):
        old=inspect.getsource(Rolling.evaluate);new=inspect.getsource(CheckpointRolling.evaluate)
        self.assertEqual(new,old.replace('run_game(self.args,ctl)','self.replay(self.args,ctl)'))
    def test_adapter_exact_and_isolated(self):
        a,b=args(789000000),args(789000001)
        baseline=[ignore_time(run_rolling_trial(x),'elapsed_seconds') for x in (a,b)]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(run_checkpoint_trial,(a,b)))
        self.assertEqual(baseline,[ignore_time(x,'elapsed_seconds') for x in results])
        self.assertTrue(all(len(x['decisions'])>1 for x in results))
    def test_audit_carry_exact(self):
        a=args(789000002)
        self.assertEqual(ignore_time(run_rolling(a,audit=True),'seconds'),
                         ignore_time(run_checkpoint_rolling(a,audit=True),'seconds'))
if __name__=='__main__':unittest.main()
