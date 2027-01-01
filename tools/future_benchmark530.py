"""Three-way cached coarse future evaluation benchmark over pinned structural candidate."""
import json
import math
import resource
import sys
from hashlib import sha256
from pathlib import Path
from time import perf_counter,process_time
from unittest.mock import patch

MODES=('reference','python','rust')

def tasks():
    from tools.profile520 import tasks as profile_cases
    # Fresh RNG seeds, frozen deck/seat/starter strata from 520.
    return [(*r[:4],831_000_000+i,r[5]) for i,r in enumerate(profile_cases())]

def compare(args,mode,lib):
    from checkpoint_trial_backend import select_structural_trial
    from tools.future530 import FutureBlock,NativeFuture
    if mode not in MODES:raise ValueError('Unknown variant')
    h=sha256();n=0;stats={}
    def observe(result,visited):
        nonlocal n
        h.update(json.dumps([result,visited],sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n')
        n+=1
    t,c=perf_counter(),process_time()
    adapter=None
    if mode!='reference':
        adapter=FutureBlock(NativeFuture(lib) if mode=='rust' else None)
        args=(adapter.agent_class(args[0]),adapter.agent_class(args[1]),*args[2:])
    raw=select_structural_trial(args,branch_observer=observe,stats=stats)
    if raw.pop('backend')['used']!='structural':raise ValueError('Structural fallback')
    raw.pop('elapsed_seconds')
    wall,cpu=perf_counter()-t,process_time()-c
    if n!=raw['simulations']-1 or n!=sum(x['simulations'] for x in raw['decisions']):
        raise ValueError('Rollout accounting')
    if adapter is not None:stats.update(adapter.stats)
    return dict(mode=mode,seed=args[5],trace=raw,branch_digest=h.hexdigest(),branches=n,wall_seconds=wall,cpu_seconds=cpu,
                peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,counters=stats)

def run(path,i,mode,lib):
    from tools import experiment434
    task=tasks()[i]
    with patch.object(experiment434,'jobs',lambda _:iter([task])),patch.object(experiment434,'compare',lambda args:compare(args,mode,lib)):
        experiment434.run(path,str(i))
    Path(f'hybrid434-{i}.json').rename(f'future530-{i}-{mode}.json')

def report():
    from tools.structural504 import validate_pair
    rows=[];provenance=None
    for i,task in enumerate(tasks()):
        arms=[]
        for mode in MODES:
            d=json.loads(Path(f'future530-{i}-{mode}.json').read_text())
            ident={k:d[k] for k in ('reference','main_sha','rule_sha','panels','train')}
            if provenance is not None and ident!=provenance:raise ValueError('Provenance')
            provenance=ident
            r,=d['rows']
            if r['mode']!=mode:raise ValueError('Wrong mode')
            if mode!='reference':
                s=r['counters']
                if s['backend_calls']+s['cache_hits']!=s['block_calls'] or s['max_cache_entries']>4096:
                    raise ValueError('Cache accounting')
                if s['native_calls']!=(s['backend_calls'] if mode=='rust' else 0):
                    raise ValueError('Native accounting')
            arms.append(r)
        for a,b in ((0,1),(0,2),(1,2)):
            validate_pair(dict(arms[a],mode='reference'),dict(arms[b],mode='candidate'),task)
        rows.append(arms)
    def total(m,k,rs=rows):return sum(r[m][k] for r in rs)
    profiles={}
    for a,b in ((0,1),(0,2),(1,2)):
        rs=[r[b]['peak_rss_kib']/r[a]['peak_rss_kib'] for r in rows]
        speed=total(a,'wall_seconds')/total(b,'wall_seconds')
        cpu=total(b,'cpu_seconds')/total(a,'cpu_seconds')
        rss=total(b,'peak_rss_kib')/total(a,'peak_rss_kib')
        wins=sum(r[a]['wall_seconds']>r[b]['wall_seconds'] for r in rows)
        strata={}
        for p in (0,1):
            for o in (0,1):
                subset=[r for r in rows if r[0]['schedule'][:2]==[p,o]]
                strata[f'{p}_{o}']=total(a,'wall_seconds',subset)/total(b,'wall_seconds',subset)
        profiles[f'{MODES[a]}_{MODES[b]}']=dict(speedup=speed,cpu_ratio=cpu,rss_ratio=rss,case_wins=wins,
            max_case_rss_ratio=max(rs),stratum_speedups=strata,
            passes=speed>=1.15 and cpu<=1 and rss<=1.10 and max(rs)<=1.20 and wins>=6 and min(strata.values())>=1)
    out=dict(cases=len(rows),exact_branches=total(0,'branches'),roots=sum(len(r[0]['trace']['decisions']) for r in rows),
        comparison=profiles,wall_seconds={m:total(i,'wall_seconds') for i,m in enumerate(MODES)},
        counters={m:{k:sum(r[i]['counters'].get(k,0) for r in rows) for k in ('future_calls','block_calls','cache_hits','backend_calls','native_calls','rows','plain_candidates','special_candidates','fallbacks')} for i,m in enumerate(MODES)},
        verdict='NATIVE_READY_FOR_INDEPENDENT_REVIEW' if profiles['reference_rust']['passes'] and profiles['python_rust']['passes'] and sum(r[2]['counters']['native_calls'] for r in rows)>=1000 else 'NO_GO_OR_INCONCLUSIVE',
        promoted=False,limitations=['Native evaluates whole plain-attack candidate blocks; special attack scoring, support bonus, legality, and RNG remain Python.',
            'Fresh seeds on existing audited deck strata; not a strength benchmark.',
            'Includes cache lookup, packing, ctypes, full rollouts and fresh process peak RSS. Cache stores only compact winner and score, bounded per match.',
            'No production changes, independent replication required before opt-in.'])
    Path('metrics530.json').write_text(json.dumps(out,allow_nan=False))
    print('FUTURE530',json.dumps(out,allow_nan=False))

if __name__=='__main__':
    if sys.argv[1]=='report':report()
    else:run(sys.argv[1],int(sys.argv[2]),sys.argv[3],sys.argv[4])
