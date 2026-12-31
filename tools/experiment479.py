"""Prospective paired latency experiment, no training or production routing."""
from pathlib import Path
from unittest.mock import patch
from statistics import mean,median
from time import perf_counter
import hashlib,json,sys
from tools import experiment434
from tools.integration469 import schedule as prior_schedule
from tools.checkpoint469 import run_checkpoint_rolling
from tools.parallel479 import run_parallel_rolling

LEVELS=(1,2,4)
N=8
BASE='17d903b678463832125ad4409e03714657a43ed5'
ORDERS=((1,2,4),(4,2,1),(2,4,1),(1,4,2),(4,1,2),(2,1,4),(1,2,4),(4,2,1))

def schedule():
    return [(*t[:4],791_000_000+i,t[5]) for i,t in enumerate(prior_schedule())]

def compare(args):
    i=args[5]-791_000_000
    runs={}
    for w in ORDERS[i]:
        t=perf_counter()
        if w==1:raw,phases=run_checkpoint_rolling(args),[]
        else:raw,phases=run_parallel_rolling(args,w)
        wall=perf_counter()-t;elapsed=raw.pop('seconds')
        runs[str(w)]=dict(trace=raw,elapsed_seconds=elapsed,wall_seconds=wall,phases=phases)
        print('CASE',i,'WORKERS',w,'SECONDS',wall,flush=True)
    result=dict(seed=args[5],runs=runs,order=list(ORDERS[i]))
    validate(result,i)
    return result

def validate(r,i):
    import math
    if r['seed']!=schedule()[i][4] or r['order']!=list(ORDERS[i]) or set(r['runs'])!={'1','2','4'}:
        raise ValueError('Configuration')
    ref=r['runs']['1']['trace']
    if ref['simulations']!=1+sum(a['simulations'] for a in ref['anchors']):raise ValueError('Rollout accounting')
    for w in LEVELS:
        s=r['runs'][str(w)]
        if s['trace']!=ref:raise ValueError('Trace divergence; no promotion')
        if not all(math.isfinite(s[k]) and s[k]>0 for k in ('elapsed_seconds','wall_seconds')):raise ValueError('Invalid timing')
        expected=[]
        if w>1:
            for a in ref['anchors']:
                for phase,count in (('discovery',24),('selection',96)):
                    expected.append((a['turn'],a['ordinal'],phase,count*len(a['legal'])))
        actual=[(p['turn'],p['ordinal'],p['phase'],p['rollouts']) for p in s['phases']]
        if actual!=expected or any(not math.isfinite(p['seconds']) or p['seconds']<=0 for p in s['phases']):raise ValueError('Phase accounting')

def run(path,i):
    task=schedule()[i]
    with patch.object(experiment434,'jobs',lambda w:iter([task]) if w==i else iter(())),patch.object(experiment434,'compare',compare):
        experiment434.run(path,str(i))
    Path(f'hybrid434-{i}.json').rename(f'parallel479-{i}.json')

def report():
    rows=[];provenance=None
    for i,task in enumerate(schedule()):
        d=json.loads(Path(f'parallel479-{i}.json').read_text())
        identity={k:d[k] for k in ('reference','main_sha','rule_sha','panels','train')}
        if provenance is not None and identity!=provenance:raise ValueError('Provenance mismatch')
        provenance=identity
        if len(d['rows'])!=1 or d['rows'][0]['schedule']!=list(task):raise ValueError('Schedule mismatch')
        r=d['rows'][0];validate(r,i);rows.append(r)
    base=sum(r['runs']['1']['wall_seconds'] for r in rows)
    perf={}
    for w in LEVELS:
        v=[r['runs'][str(w)] for r in rows];sec=sum(x['wall_seconds'] for x in v)
        ratios=[r['runs']['1']['wall_seconds']/r['runs'][str(w)]['wall_seconds'] for r in rows]
        perf[str(w)]=dict(wall_seconds=sec,speedup=base/sec,savings=1-sec/base,median_case_speedup=median(ratios),
            faster_cases=sum(x>1 for x in ratios),case_speedups=ratios,
            strata={f'{p}_{o}':sum(rows[j]['runs']['1']['wall_seconds'] for j,t in enumerate(schedule()) if t[:2]==(p,o))/sum(rows[j]['runs'][str(w)]['wall_seconds'] for j,t in enumerate(schedule()) if t[:2]==(p,o)) for p in (0,1) for o in (0,1)},
            discovery_seconds=sum(p['seconds'] for x in v for p in x['phases'] if p['phase']=='discovery'),
            selection_seconds=sum(p['seconds'] for x in v for p in x['phases'] if p['phase']=='selection'))
    roots=sum(len(r['runs']['1']['trace']['anchors']) for r in rows)
    rollouts=sum(r['runs']['1']['trace']['simulations'] for r in rows)
    changes=sum(a['suffix_changes'] for r in rows for a in r['runs']['1']['trace']['anchors'])
    eligible=[int(w) for w in ('2','4') if perf[w]['speedup']>=1.10 and perf[w]['faster_cases']>=6 and min(perf[w]['strata'].values())>=1.0]
    out=dict(base=BASE,exact_cases=len(rows),matched_executions=len(rows)*3,roots=roots,rollouts_per_level=rollouts,
        suffix_changes=changes,performance=perf,eligible_for_replication=eligible if roots>=10 and changes>0 and rollouts>=1000 else [],
        verdict='EXACT_PARITY_MEASURED',promoted=False,default_changed=False,
        limitations=['Linux fork in an isolated single-match benchmark, not released or safe inside a multithreaded web server.',
            'No policy change; performance measured on eight fresh seeds with same input roster; no quality superiority claim.',
            'Fork overhead included; dependence-ordered tree training remains sequential.'])
    Path('metrics479.json').write_text(json.dumps(out,allow_nan=False));print('RESULT479',json.dumps(out,allow_nan=False))
if __name__=='__main__':
    if sys.argv[1]=='report':report()
    else:run(sys.argv[1],int(sys.argv[2]))
