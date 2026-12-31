"""Clean-main integration gate, only the released optional four-root mode."""
from pathlib import Path
from random import Random
from unittest.mock import patch
from collections import Counter
import json,sys
from tools import experiment434
from tools.analysis434 import MAIN_SHA,NEURAL195_SHA,FROZEN_HASH
from ismcts_rolling_trial import run_rolling_trial
from checkpoint_trial_backend import run_checkpoint_trial

N=8
START=789_000_000
def schedule():
    rng=Random(46901);rows=[]
    for panel,size in ((0,40),(1,12)):
        ds=rng.sample(range(size),8)
        for opponent in (0,1):
            for j in (0,1):
                k=4*opponent+2*j
                rows.append((panel,opponent,ds[k],ds[k+1],START+len(rows),(panel^opponent^j)+2*j))
    return rows

def compare(args):
    a={}
    order=(False,True) if args[5]%2==0 else (True,False)
    for fast in order:a[fast]=(run_checkpoint_trial if fast else run_rolling_trial)(args)
    clean=lambda v:{k:x for k,x in v.items() if k!='elapsed_seconds'}
    if clean(a[False])!=clean(a[True]):raise ValueError('Adapter decision mismatch')
    b=a[False]
    return dict(seed=args[5],exact=True,roots=len(b['decisions']),rollouts=b['simulations']-1,result=b['result'],
        later_roots=sum(x['turn']>4 for x in b['decisions']),suffix_changes=sum(x['suffix_changes'] for x in b['decisions']),
        full_seconds=a[False]['elapsed_seconds'],restored_seconds=a[True]['elapsed_seconds'])

def run(path,i):
    task=schedule()[i]
    with patch.object(experiment434,'jobs',lambda w:iter([task]) if w==i else iter(())),patch.object(experiment434,'compare',compare):
        experiment434.run(path,str(i))
    src=Path(f'hybrid434-{i}.json');src.rename(f'integration469-{i}.json')

def group(rows):
    if not rows or any(not x['exact'] or min(x['full_seconds'],x['restored_seconds'])<=0 for x in rows):
        raise ValueError('Parity')
    full=sum(x['full_seconds'] for x in rows);restored=sum(x['restored_seconds'] for x in rows)
    return dict(cases=len(rows),rollouts=sum(x['rollouts'] for x in rows),roots=sum(x['roots'] for x in rows),
        later_roots=sum(x['later_roots'] for x in rows),suffix_changes=sum(x['suffix_changes'] for x in rows),
        full_seconds=full,restored_seconds=restored,speedup=full/restored,savings=1-restored/full,
        slower_cases=sum(x['restored_seconds']>x['full_seconds'] for x in rows))

def report():
    rows=[];panel=train=None
    for i,task in enumerate(schedule()):
        d=json.loads(Path(f'integration469-{i}.json').read_text())
        if (d['main_sha']!=MAIN_SHA or d['reference']!=NEURAL195_SHA or d['rule_sha']!=FROZEN_HASH or
            (i and (d['panels']!=panel or d['train']!=train)) or len(d['rows'])!=1 or d['rows'][0]['schedule']!=list(task)
            or d['rows'][0]['seed']!=task[4] or [len(set(p)) for p in d['panels']]!=[40,12]
            or len(set(d['train']))!=96 or set(sum(d['panels'],[]))&set(d['train'])):raise ValueError('Provenance')
        panel,train=d['panels'],d['train'];rows.extend(d['rows'])
    q=group(rows);groups={f'{p}_{o}':group([r for r in rows if r['schedule'][:2]==[p,o]]) for p in (0,1) for o in (0,1)}
    ready=(len(rows)==N and q['rollouts']>=1000 and q['later_roots']>0 and q['suffix_changes']>0 and q['speedup']>=1.15
           and all(v['cases']==2 and v['roots']>0 and v['speedup']>=1.0 for v in groups.values()))
    out=dict(overall=q,groups=groups,rows=rows,verdict='READY_FOR_OPT_IN_SPEED_RELEASE' if ready else 'NO_GO_OR_INCONCLUSIVE',
             promoted=False,default_changed=False,limitations=['Unrouted candidate; real UI activation and release verification follow.',
               'Exact visible decision/results, no new quality claim. Eight new seeds; no fitting.'])
    Path('metrics469.json').write_text(json.dumps(out,allow_nan=False));print('RESULT469',json.dumps(out,allow_nan=False))
if __name__=='__main__':
    if len(sys.argv)==2 and sys.argv[1]=='report':report()
    else:run(sys.argv[1],int(sys.argv[2]))
