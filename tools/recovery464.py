"""Recover only the two timed-out cases, separately per policy.

Use unchanged full/restore execution and original gates. Report progress
at each root and phase; do not change worlds, seeds, budgets or decisions.
"""
import json,sys
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from tools import experiment434,live454,replicate459

MISSING=(2,3)
MODES=('four','hybrid')
ARCHIVE_RUN=52905169813

def compare(args,mode):
    if mode not in MODES:raise ValueError('Mode')
    cls=replicate459.AuditedFour if mode=='four' else live454.AuditedHybrid
    original=cls.evaluate;execute=live454.execution
    phase='not-started'
    def evaluate(self,rec):
        root=len(self.anchors)+1;e=rec['event'];t=perf_counter()
        print('ROOT_START',mode,phase,'seed',args[5],'root',root,'turn',e['turn'],'actions',len(e['legal']),flush=True)
        choice=original(self,rec)
        print('ROOT_DONE',mode,phase,'seed',args[5],'root',root,'seconds',round(perf_counter()-t,2),flush=True)
        return choice
    def execution(a,restored):
        nonlocal phase
        phase='restored' if restored else 'full'
        print('PHASE_START',mode,phase,'seed',args[5],flush=True)
        result=execute(a,restored)
        print('PHASE_DONE',mode,phase,'seed',args[5],'seconds',round(result[1],2),flush=True)
        return result
    with patch.object(cls,'evaluate',evaluate),patch.object(live454,'execution',execution):
        v=replicate459.four(args) if mode=='four' else live454.compare(args)
    return dict(seed=args[5],**{mode:v})

def run(path,index,mode):
    if index not in MISSING or mode not in MODES:raise ValueError('Recovery schedule')
    task=replicate459.schedule()[index]
    with patch.object(experiment434,'jobs',lambda i:iter([task]) if i==index else iter(())),patch.object(experiment434,'compare',lambda args:compare(args,mode)):
        experiment434.run(path,str(index))
    src=Path(f'hybrid434-{index}.json');d=json.loads(src.read_text())
    if len(d['rows'])!=1 or d['rows'][0]['schedule']!=list(task) or mode not in d['rows'][0]:raise ValueError('Recovery schedule')
    src.rename(f'recovery464-{mode}-{index}.json')
if __name__=='__main__':run(sys.argv[1],int(sys.argv[2]),sys.argv[3])
