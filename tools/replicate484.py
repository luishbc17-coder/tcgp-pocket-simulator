"""Independent replication of the frozen intra-match optimization; no new policy."""
from itertools import permutations
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter
from unittest.mock import patch
import json, math, resource, sys

BASE='3bc603cfc8a36993493952ad1708317448155239'
START=793_000_000
LEVELS=(1,2,4)
ORDERS=tuple(permutations(LEVELS))*2
N=12

def schedule():
    rng=Random(484731);rows=[]
    for p,size in ((0,40),(1,12)):
        ds=rng.sample(range(size),12)
        for o in (0,1):
            for j in range(3):
                k=6*o+2*j
                rows.append((p,o,ds[k],ds[k+1],START+len(rows),len(rows)%4))
    return rows

def cpu_seconds():
    a=resource.getrusage(resource.RUSAGE_SELF);b=resource.getrusage(resource.RUSAGE_CHILDREN)
    return a.ru_utime+a.ru_stime+b.ru_utime+b.ru_stime

def compare(args):
    from tools.checkpoint469 import run_checkpoint_rolling
    from tools.parallel479 import run_parallel_rolling
    i=args[5]-START;runs={}
    for w in ORDERS[i]:
        c0=cpu_seconds();t=perf_counter()
        if w==1:raw,phases=run_checkpoint_rolling(args),[]
        else:raw,phases=run_parallel_rolling(args,w)
        wall=perf_counter()-t;cpu=cpu_seconds()-c0;elapsed=raw.pop('seconds')
        runs[str(w)]=dict(trace=raw,elapsed_seconds=elapsed,wall_seconds=wall,cpu_seconds=cpu,phases=phases)
        print('CASE',i,'WORKERS',w,'SECONDS',wall,'CPU',cpu,flush=True)
    result=dict(seed=args[5],order=list(ORDERS[i]),runs=runs)
    validate(result,i)
    return result

def positive(v):return type(v) in (float,int) and math.isfinite(v) and v>0

def validate(row,i):
    if row['seed']!=schedule()[i][4] or row['order']!=list(ORDERS[i]) or set(row['runs'])!={'1','2','4'}:
        raise ValueError('Configuration mismatch')
    ref=row['runs']['1']['trace'];a=ref['anchors']
    if ref['simulations']!=1+sum(x['simulations'] for x in a):raise ValueError('Rollout accounting')
    for w in LEVELS:
        v=row['runs'][str(w)]
        if v['trace']!=ref:raise ValueError('Exact trace mismatch')
        if not all(positive(v[k]) for k in ('wall_seconds','elapsed_seconds','cpu_seconds')):raise ValueError('Invalid timing')
        expected=[] if w==1 else [(x['turn'],x['ordinal'],name,n*len(x['legal'])) for x in a for name,n in (('discovery',24),('selection',96))]
        actual=[(p['turn'],p['ordinal'],p['phase'],p['rollouts']) for p in v['phases']]
        if actual!=expected or any(not positive(p['seconds']) for p in v['phases']):raise ValueError('Phase accounting')

def run(path,i):
    from tools import experiment434
    task=schedule()[i]
    with patch.object(experiment434,'jobs',lambda w:iter([task]) if w==i else iter(())),patch.object(experiment434,'compare',compare):
        experiment434.run(path,str(i))
    Path(f'hybrid434-{i}.json').rename(f'replicate484-{i}.json')

def summarize(rows):
    tasks=schedule()
    if len(rows)!=N:raise ValueError('Incomplete replication')
    for i,row in enumerate(rows):
        if row['schedule']!=list(tasks[i]):raise ValueError('Unexpected schedule')
        validate(row,i)
    def sum_for(w,indices,key='wall_seconds'):
        return sum(rows[i]['runs'][str(w)][key] for i in indices)
    all_indices=range(N);base=sum_for(1,all_indices);base_cpu=sum_for(1,all_indices,'cpu_seconds')
    perf={}
    for w in LEVELS:
        total=sum_for(w,all_indices);cpu=sum_for(w,all_indices,'cpu_seconds')
        ratios=[sum_for(1,[i])/sum_for(w,[i]) for i in all_indices]
        strata={}
        for p in (0,1):
            for o in (0,1):
                inds=[j for j,t in enumerate(tasks) if t[:2]==(p,o)]
                if len(inds)!=3:raise ValueError('Stratum count')
                strata[f'{p}_{o}']=sum_for(1,inds)/sum_for(w,inds)
        perf[str(w)]=dict(wall_seconds=total,speedup=base/total,savings=1-total/base,
            median_case_speedup=median(ratios),faster_cases=sum(x>1 for x in ratios),case_speedups=ratios,strata=strata,
            cpu_seconds=cpu,cpu_ratio=cpu/base_cpu,parallel_efficiency=(base/total)/w,
            discovery_seconds=sum(p['seconds'] for r in rows for p in r['runs'][str(w)]['phases'] if p['phase']=='discovery'),
            selection_seconds=sum(p['seconds'] for r in rows for p in r['runs'][str(w)]['phases'] if p['phase']=='selection'))
    refs=[r['runs']['1']['trace'] for r in rows];roots=sum(len(x['anchors']) for x in refs)
    rollouts=sum(x['simulations'] for x in refs);changes=sum(a['suffix_changes'] for x in refs for a in x['anchors'])
    eligible=[int(w) for w in ('2','4') if perf[w]['speedup']>=1.10 and perf[w]['faster_cases']>=9 and min(perf[w]['strata'].values())>=1.0]
    ready=eligible if roots>=16 and changes>0 and rollouts>=1000 else []
    return dict(base=BASE,exact_cases=N,matched_executions=N*3,roots=roots,rollouts_per_level=rollouts,suffix_changes=changes,
        performance=perf,ready_for_portable_isolation_prototype=ready,
        verdict='REPLICATED_LATENCY_GAIN' if ready else 'EXACT_PARITY_NO_REPLICATED_SPEED_GATE',promoted=False,default_changed=False,
        limitations=['Fresh held-out performance matchups only; same frozen policy, not better decision quality.',
          'CPU seconds include child user/system time; not billed core-hours.',
          'Linux fork prototype only; portable isolation and UI gate separate.'])

def report():
    rows=[];provenance=None
    for i,task in enumerate(schedule()):
        d=json.loads(Path(f'replicate484-{i}.json').read_text())
        identity={k:d[k] for k in ('reference','main_sha','rule_sha','panels','train')}
        if provenance is not None and identity!=provenance:raise ValueError('Provenance mismatch')
        provenance=identity
        if [len(set(p)) for p in identity['panels']]!=[40,12] or len(set(identity['train']))!=96 or set(sum(identity['panels'],[]))&set(identity['train']):raise ValueError('Holdout overlap')
        if len(d['rows'])!=1 or d['rows'][0]['schedule']!=list(task):raise ValueError('Schedule mismatch')
        rows.extend(d['rows'])
    v=summarize(rows);Path('metrics484.json').write_text(json.dumps(v,allow_nan=False));print('RESULT484',json.dumps(v,allow_nan=False))

if __name__=='__main__':
    if sys.argv[1]=='report':report()
    else:run(sys.argv[1],int(sys.argv[2]))
