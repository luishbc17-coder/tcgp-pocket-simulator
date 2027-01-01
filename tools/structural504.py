"""Independent 504 parity, speed and fresh-process RSS gate."""
from hashlib import sha256
from pathlib import Path
from random import Random
from time import perf_counter,process_time
from unittest.mock import patch
import json,math,resource,sys

MODES=('reference','candidate')
START=798_000_000

def schedule(start=START,seed=504732):
    rng=Random(seed);rows=[]
    for p,size in ((0,40),(1,12)):
        ds=rng.sample(range(size),8)
        for o in (0,1):
            for j in (0,1):
                k=4*o+2*j
                rows.append((p,o,ds[k],ds[k+1],start+len(rows),(p^o^j)+2*j))
    return rows

def compare(args,mode,*,routed=False,runner=None):
    from checkpoint_trial_backend import run_checkpoint_trial,run_structural_trial,select_structural_trial
    h=sha256();n=0;stats={}
    def observe(result,visited):
        nonlocal n
        h.update(json.dumps([result,visited],sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n')
        n+=1
    t,c=perf_counter(),process_time()
    candidate=select_structural_trial if routed else run_structural_trial
    if runner is not None:raw=runner(args,branch_observer=observe,stats=stats)
    else:raw=(candidate(args,branch_observer=observe,stats=stats) if mode=='candidate'
              else run_checkpoint_trial(args,branch_observer=observe))
    if routed and mode=='candidate':
        if raw.pop('backend')['used']!='structural':raise ValueError('Unexpected fallback in benchmark')
    wall,cpu=perf_counter()-t,process_time()-c
    raw.pop('elapsed_seconds')
    if n!=raw['simulations']-1 or n!=sum(x['simulations'] for x in raw['decisions']):
        raise ValueError('Rollout accounting')
    return dict(mode=mode,seed=args[5],trace=raw,branch_digest=h.hexdigest(),branches=n,
                wall_seconds=wall,cpu_seconds=cpu,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                counters=stats)

def run(path,i,mode,*,tasks=None,prefix='structural504',routed=False,runner=None):
    from tools import experiment434
    if runner is None and mode not in MODES:raise ValueError('Unknown mode')
    task=(tasks or schedule())[i]
    # Fixture loader only: no runtime method or copy hooks.
    with patch.object(experiment434,'jobs',lambda w:iter([task]) if w==i else iter(())), patch.object(experiment434,'compare',lambda args:compare(args,mode,routed=routed,runner=runner)):
        experiment434.run(path,str(i))
    Path(f'hybrid434-{i}.json').rename(f'{prefix}-{i}-{mode}.json')

def validate_pair(a,b,task,modes=MODES):
    for mode,r in zip(modes,(a,b)):
        if r['mode']!=mode or r['schedule']!=list(task) or r['seed']!=task[4] or r['trace']['seed']!=task[4]:
            raise ValueError('Pair identity')
        if not all(math.isfinite(r[k]) and r[k]>0 for k in ('wall_seconds','cpu_seconds','peak_rss_kib')):
            raise ValueError('Invalid measurement')
        if r['branches']!=r['trace']['simulations']-1 or r['branches']!=sum(x['simulations'] for x in r['trace']['decisions']):
            raise ValueError('Rollout accounting')
    if any(a[k]!=b[k] for k in ('trace','branch_digest','branches')):
        raise ValueError('Exact parity failed')
    if b['branches'] and not all(b['counters'].get(k,0)>0 for k in ('graph_copies','rng_copies','immutable_objects','projection_copies')):
        raise ValueError('Candidate not exercised')

def report(*,tasks=None,prefix='structural504',modes=MODES,output=None,validate_extra=None):
    rows=[];provenance=None
    for i,task in enumerate(tasks or schedule()):
        pair=[]
        for mode in modes:
            d=json.loads(Path(f'{prefix}-{i}-{mode}.json').read_text())
            ident={k:d[k] for k in ('reference','main_sha','rule_sha','panels','train')}
            if provenance is not None and ident!=provenance:raise ValueError('Provenance mismatch')
            provenance=ident
            panels,train=ident['panels'],ident['train']
            if [len(set(p)) for p in panels]!=[40,12] or len(set(train))!=96 or set(sum(panels,[]))&set(train) or set(panels[0])&set(panels[1]):
                raise ValueError('Holdout overlap')
            row,=d['rows'];pair.append(row)
        validate_pair(*pair,task,modes=modes)
        if validate_extra:validate_extra(*pair)
        rows.append(pair)
    def total(mode,key,ps=rows):return sum(p[mode][key] for p in ps)
    def speed(ps):return total(0,'wall_seconds',ps)/total(1,'wall_seconds',ps)
    strata={f'{p}_{o}':speed([r for r in rows if r[0]['schedule'][:2]==[p,o]]) for p in (0,1) for o in (0,1)}
    ratios=[b['peak_rss_kib']/a['peak_rss_kib'] for a,b in rows]
    case_speedups=[speed([r]) for r in rows]
    cpu_ratio=total(1,'cpu_seconds')/total(0,'cpu_seconds')
    rss_ratio=total(1,'peak_rss_kib')/total(0,'peak_rss_kib')
    branches=total(0,'branches');roots=sum(len(p[0]['trace']['decisions']) for p in rows)
    ready=(branches>=1000 and roots>=12 and speed(rows)>=1.15 and cpu_ratio<=1 and
           sum(s>1 for s in case_speedups)>=6 and min(strata.values())>=1 and
           rss_ratio<=1.10 and max(ratios)<=1.20)
    out=dict(exact_cases=len(rows),exact_branches=branches,roots=roots,wall_speedup=speed(rows),
             reference_seconds=total(0,'wall_seconds'),candidate_seconds=total(1,'wall_seconds'),
             cpu_ratio=cpu_ratio,rss_ratio=rss_ratio,peak_rss_case_ratios=ratios,
             reference_rss_kib=[a['peak_rss_kib'] for a,b in rows],candidate_rss_kib=[b['peak_rss_kib'] for a,b in rows],
             case_speedups=case_speedups,stratum_speedups=strata,
             verdict='READY_FOR_REVIEW_NOT_RELEASE' if ready else 'NO_GO_OR_INCONCLUSIVE',promoted=False,
             limitations=['Fresh Linux process peak RSS includes imports and model; not allocation-level memory.',
                          'Exact rollout/trace parity on sampled holdouts, not exhaustive equivalence.',
                          'Default and optional UI routes unchanged; full regression is a separate required job.'])
    out['modes']=list(modes)
    out['counters']={mode:{k:(max if k.startswith('max_') else sum)(p[i]['counters'].get(k,0) for p in rows) for k in sorted(set().union(*(p[i]['counters'] for p in rows)))} for i,mode in enumerate(modes)}
    Path((output or f'metrics{prefix[-3:]}')+'.json').write_text(json.dumps(out,allow_nan=False))
    print(output or f'RESULT{prefix[-3:]}',json.dumps(out,allow_nan=False))
    return out

if __name__=='__main__':
    if sys.argv[1]=='report': report()
    else: run(sys.argv[1],int(sys.argv[2]),sys.argv[3])
