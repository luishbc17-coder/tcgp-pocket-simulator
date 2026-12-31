"""Isolated structural copy experiment; never imported by the runtime."""
from contextlib import contextmanager, nullcontext
from dataclasses import fields
from hashlib import sha256
from pathlib import Path
from random import Random
from time import perf_counter, process_time
from unittest.mock import patch
import cProfile, pstats, resource, json, sys, math

START = 795_000_000
N = 8

@contextmanager
def share_metadata(Card, Attack):
    classes = (Card, Attack)
    declared = {cls: set(f.name for f in fields(cls)) for cls in classes}
    if any(not cls.__dataclass_params__.frozen or hasattr(cls, '__deepcopy__') for cls in classes):
        raise ValueError('Requires unmodified frozen metadata classes')
    verified = {}
    stats = dict(shared_calls=0, unique_objects=0)
    def validate(value):
        kind = type(value)
        if kind in (str, int, bool, type(None)):
            return
        if kind is tuple:
            for item in value: validate(item)
            return
        if kind not in classes:
            raise ValueError('Unexpected mutable or subclass metadata')
        if id(value) not in verified:
            if set(vars(value)) != declared[kind]:
                raise ValueError('Unexpected metadata attributes')
            for item in vars(value).values(): validate(item)
            verified[id(value)] = value  # strong reference prevents ID reuse
            stats['unique_objects'] += 1
    def copy_leaf(self, memo):
        validate(self)
        memo[id(self)] = self
        stats['shared_calls'] += 1
        return self
    with patch.object(Card, '__deepcopy__', copy_leaf, create=True), patch.object(Attack, '__deepcopy__', copy_leaf, create=True):
        yield stats

def schedule(start=START, schedule_seed=489731):
    rng = Random(schedule_seed)
    rows = []
    for p, size in ((0,40),(1,12)):
        ds = rng.sample(range(size),8)
        for o in (0,1):
            for j in (0,1):
                k = 4*o+2*j
                rows.append((p,o,ds[k],ds[k+1],start+len(rows),(p^o^j)+2*j))
    return rows

def compare(args, candidate=None, profile=False):
    from battle_engine import Card, Attack
    from tools.checkpoint469 import CheckpointRolling
    from checkpoint_trial_backend import run_checkpoint_trial
    replay = CheckpointRolling.replay
    runs = {}
    profiles = {}
    order = ('reference','shared') if args[5]%2==0 else ('shared','reference')
    for name in list(order) + (['profile_'+m for m in order] if profile else []):
        prof = cProfile.Profile() if name.startswith('profile_') else None
        mode = name.removeprefix('profile_')
        h = sha256()
        count = 0
        def record(self, a, ctl):
            nonlocal count
            result = replay(self, a, ctl)
            h.update(json.dumps([result,ctl.visited],sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n')
            count += 1
            return result
        ctx = (candidate() if candidate else share_metadata(Card, Attack)) if mode=='shared' else nullcontext({})
        cpu0,t0=process_time(),perf_counter()
        with ctx as stats, patch.object(CheckpointRolling,'replay',record):
            raw = prof.runcall(run_checkpoint_trial,args) if prof else run_checkpoint_trial(args)
        elapsed,cpu=perf_counter()-t0,process_time()-cpu0
        raw.pop('elapsed_seconds')
        sample = dict(trace=raw, branch_digest=h.hexdigest(), branches=count,
                      wall_seconds=elapsed,cpu_seconds=cpu,metadata=stats)
        if prof:
            for k in ('trace','branch_digest','branches'):
                if sample[k]!=runs[mode][k]: raise ValueError('Profiling changed '+k)
            ps=pstats.Stats(prof)
            copy_callers=[dict(file=Path(f).name,line=l,function=n,callers=[dict(file=Path(cf).name,line=cl,function=cn,calls=v[1],self_seconds=v[2],cumulative_seconds=v[3]) for (cf,cl,cn),v in sorted(callers.items(),key=lambda x:x[1][3],reverse=True)[:12]]) for (f,l,n),(_,_,_,_,callers) in ps.stats.items() if n in ('deepcopy','copy','_clone','_sequence_options')]
            profiles[mode]=dict(total_self_seconds=ps.total_tt,copy_callers=copy_callers,hot=[dict(file=Path(f).name,line=l,function=n,calls=nc,self_seconds=tt,cumulative_seconds=ct) for (f,l,n),(cc,nc,tt,ct,_) in sorted(ps.stats.items(),key=lambda x:x[1][2],reverse=True)[:25]])
        else: runs[mode]=sample
        print('SEED',args[5],mode,'SECONDS',elapsed,'BRANCHES',count,'METADATA',stats,flush=True)
    validate(runs)
    return dict(runs=runs,seed=args[5],order=list(order),profiles=profiles,peak_process_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)

def validate(runs):
    a,b=(runs[k] for k in ('reference','shared'))
    for k in ('trace','branch_digest','branches'):
        if a[k]!=b[k]: raise ValueError('Branch or policy divergence: '+k)
    for r in (a,b):
        t=r['trace']
        if r['branches']!=t['simulations']-1 or r['branches']!=sum(x['simulations'] for x in t['decisions']):
            raise ValueError('Rollout accounting')
        if not all(math.isfinite(r[k]) and r[k]>0 for k in ('wall_seconds','cpu_seconds')): raise ValueError('Invalid timing')
    if a['branches'] and not any(b['metadata'].values()): raise ValueError('Optimization not exercised')

def run(path,i,tasks=None,comparator=compare,prefix='immutable489'):
    from tools import experiment434
    task=(tasks or schedule())[i]
    with patch.object(experiment434,'jobs',lambda w:iter([task]) if w==i else iter(())), patch.object(experiment434,'compare',comparator):
        experiment434.run(path,str(i))
    Path(f'hybrid434-{i}.json').rename(f'{prefix}-{i}.json')

def report(tasks=None,prefix='immutable489',candidate_name='immutable_metadata',expected_profiles=0):
    rows=[]; provenance=None
    tasks=tasks or schedule()
    for i,task in enumerate(tasks):
        d=json.loads(Path(f'{prefix}-{i}.json').read_text())
        ident={k:d[k] for k in ('reference','main_sha','rule_sha','panels','train')}
        if provenance is not None and ident!=provenance: raise ValueError('Provenance mismatch')
        provenance=ident
        if [len(set(p)) for p in ident['panels']]!=[40,12] or len(set(ident['train']))!=96 or set(sum(ident['panels'],[]))&set(ident['train']):
            raise ValueError('Holdout overlap')
        row,=d['rows']
        if row['schedule']!=list(task) or row['seed']!=task[4]: raise ValueError('Schedule mismatch')
        validate(row['runs']); rows.append(row)
    def total(mode,key,rr=rows): return sum(r['runs'][mode][key] for r in rr)
    def ratio(rr): return total('reference','wall_seconds',rr)/total('shared','wall_seconds',rr)
    strata={f'{p}_{o}':ratio([r for r in rows if r['schedule'][:2]==[p,o]]) for p in (0,1) for o in (0,1)}
    cases=[ratio([r]) for r in rows]
    branches=total('reference','branches')
    refs=[r['runs']['reference']['trace'] for r in rows]
    roots=sum(len(r['decisions']) for r in refs)
    speed=ratio(rows); cpu=total('shared','cpu_seconds')/total('reference','cpu_seconds')
    ready=branches>=1000 and roots>=12 and speed>=1.15 and cpu<=1 and sum(x>1 for x in cases)>=6 and min(strata.values())>=1
    profile_rows=[dict(seed=r['seed'],profiles=r['profiles']) for r in rows if r.get('profiles')]
    if len(profile_rows)!=expected_profiles: raise ValueError('Missing profile cases')
    counters=sorted(set().union(*(r['runs']['shared']['metadata'] for r in rows)))
    if candidate_name=='metadata_rng_projection' and any(sum(r['runs']['shared']['metadata'].get(k,0) for r in rows)<=0 for k in ('rng_copies','projection_copies','shared_calls')):
        raise ValueError('Candidate component not exercised')
    out=dict(candidate=candidate_name,exact_cases=len(tasks),exact_branches=branches,roots=roots,wall_speedup=speed,cpu_ratio=cpu,
             case_speedups=cases,stratum_speedups=strata,reference_seconds=total('reference','wall_seconds'),
             shared_seconds=total('shared','wall_seconds'),candidate_counters={k:sum(r['runs']['shared']['metadata'].get(k,0) for r in rows) for k in counters},
             profiles=profile_rows,peak_process_rss_kib=max(r.get('peak_process_rss_kib',0) for r in rows),
             verdict='REPLICATE_STRUCTURAL_GAIN' if ready else 'NO_GO_OR_INCONCLUSIVE',promoted=False,
             limitations=['Experimental scoped hooks, no production change; identical traces and per-branch outcomes, not exhaustive correctness.',
                          'Both modes include identical branch-digest instrumentation; speed estimates are diagnostic.',
                          'Peak RSS is combined process high-water mark, not paired memory evidence; profile timing excluded.'])
    if candidate_name=='immutable_metadata':
        out.update(shared_calls=out['candidate_counters']['shared_calls'],max_unique_objects=max(r['runs']['shared']['metadata']['unique_objects'] for r in rows))
    Path('metrics'+prefix[-3:]+'.json').write_text(json.dumps(out,allow_nan=False));print('RESULT'+prefix[-3:],json.dumps(out,allow_nan=False))

if __name__=='__main__':
    if sys.argv[1]=='report': report()
    else: run(sys.argv[1],int(sys.argv[2]))
