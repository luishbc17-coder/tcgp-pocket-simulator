"""Three-way paired match benchmark: structural, Python cache, native cache."""
import sys
from tools import structural504 as harness

TASKS=harness.schedule(800_000_000,514731)
MODES=('reference','python','rust')

def runner(mode,lib_path):
    from checkpoint_trial_backend import select_structural_trial
    from tools.native_energy514 import NativeBatch,PayableBatch
    if mode not in MODES:raise ValueError('Unknown variant')
    def execute(args,*,branch_observer,stats):
        batch=None
        if mode!='reference':
            batch=PayableBatch(NativeBatch(lib_path) if mode=='rust' else None)
            args=(batch.agent_class(args[0]),batch.agent_class(args[1]),*args[2:])
        raw=select_structural_trial(args,branch_observer=branch_observer,stats=stats)
        if raw.pop('backend')['used']!='structural':raise ValueError('Unexpected structural fallback')
        if batch is not None:stats.update(batch.stats)
        return raw
    return execute

def check(a,b):
    for row in (a,b):
        s=row['counters']
        if row['mode']!='reference' and row['branches']:
            if not s.get('payable_calls') or not s.get('batch_calls'):
                raise ValueError('Batch not exercised')
            if s['max_cache_entries']>4096:raise ValueError('Unbounded cache')
            if row['mode']=='rust' and s['native_calls']!=s['batch_calls']:
                raise ValueError('Native was not used for every supported batch')
            if row['mode']=='python' and s['native_calls']:raise ValueError('Control used Rust')

def report():
    # Same immutable reference rows reused; no extra reference executions.
    for left,right in (('reference','python'),('reference','rust'),('python','rust')):
        harness.report(tasks=TASKS,prefix='native514',modes=(left,right),
                       output=f'metrics514-{left}-{right}',validate_extra=check)

if __name__=='__main__':
    if sys.argv[1]=='report':report()
    else:
        mode=sys.argv[3]
        harness.run(sys.argv[1],int(sys.argv[2]),mode,tasks=TASKS,prefix='native514',runner=runner(mode,sys.argv[4]))
