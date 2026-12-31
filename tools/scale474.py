"""Read-only scalability audit of the released checkpoint policy.

Independent matches only: no changes to search roots, worlds, policy or engine.
Run each fixed case at every concurrency level; keep full public traces and
measure end-to-end latency, CPU time, worker RSS and separate cProfile samples.
"""
import cProfile
import hashlib
import json
import math
import multiprocessing as mp
import os
import platform
import pstats
import resource
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

BASE = 'f3a9ae85ff467a5af2eed81781185f3d267ca86f'
LEVELS = (1, 2, 4)
BLOCKS = ((0, 2, 4, 6), (1, 3, 5, 7))
ORDERS = (LEVELS, tuple(reversed(LEVELS)))

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

def one(work):
    path, i, profile = work
    from tools import experiment434
    from tools.integration469 import schedule
    from checkpoint_trial_backend import run_checkpoint_trial
    task = schedule()[i]
    prof = cProfile.Profile() if profile else None
    def compare(args):
        trace = prof.runcall(run_checkpoint_trial, args) if prof else run_checkpoint_trial(args)
        elapsed = trace.pop('elapsed_seconds')
        if trace['seed'] != task[4] or not trace['experimental'] or trace['max_roots'] != 4:
            raise ValueError('Wrong released policy')
        if trace['simulations'] != 1 + sum(x['simulations'] for x in trace['decisions']):
            raise ValueError('Broken rollout accounting')
        return dict(trace=trace, digest=digest(trace), engine_seconds=elapsed)
    t0, cpu0 = perf_counter(), process_time()
    # Each active case has a unique output filename, even across processes.
    with patch.object(experiment434, 'jobs', lambda w: iter([task]) if w == i else iter(())), patch.object(experiment434, 'compare', compare):
        experiment434.run(path, str(i))
    elapsed, cpu = perf_counter()-t0, process_time()-cpu0
    p = Path(f'hybrid434-{i}.json')
    raw = json.loads(p.read_text()); p.unlink()
    row, = raw['rows']
    if row['schedule'] != list(task):
        raise ValueError('Schedule mismatch')
    row.update(case=i, wall_seconds=elapsed, cpu_seconds=cpu,
               peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
               worker_pid=os.getpid(),
               provenance={k: raw[k] for k in ('reference','main_sha','rule_sha','panels','train')})
    if prof:
        stats = pstats.Stats(prof).stats
        row['profile'] = [dict(file=Path(f).name,line=l,function=n,calls=nc,self_seconds=tt,cumulative_seconds=ct)
                          for (f,l,n),(cc,nc,tt,ct,_) in sorted(stats.items(),key=lambda x:x[1][2],reverse=True)[:35]]
    return row

def run(path, block):
    cases = BLOCKS[block]
    reports = {}
    for workers in ORDERS[block]:
        t0 = perf_counter()
        with ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context('spawn')) as pool:
            rows = list(pool.map(one, [(path, i, False) for i in cases], chunksize=1))
        reports[str(workers)] = dict(wall_seconds=perf_counter()-t0, rows=rows)
        print(f'BLOCK={block} WORKERS={workers} SECONDS={reports[str(workers)]["wall_seconds"]:.3f}',flush=True)
    # Profiling overhead is deliberately excluded from every timing comparison.
    prof = one((path,cases[0],True))
    data = dict(base=BASE, block=block, order=list(ORDERS[block]),
                cpu_count=len(os.sched_getaffinity(0)) if hasattr(os,'sched_getaffinity') else os.cpu_count(),
                platform=platform.platform(), python=platform.python_version(),
                results=reports, profile=prof)
    validate(data)
    Path(f'scale474-{block}.json').write_text(json.dumps(data,allow_nan=False))

def positive(x):
    return type(x) in (float,int) and math.isfinite(x) and x > 0

def validate(d):
    block=d['block']; cases=BLOCKS[block]
    if d['base']!=BASE or d['order']!=list(ORDERS[block]) or set(d['results'])!={str(w) for w in LEVELS}:
        raise ValueError('Configuration mismatch')
    ref=d['results']['1']['rows']
    for level in LEVELS:
        v=d['results'][str(level)]
        if not positive(v['wall_seconds']) or [r['case'] for r in v['rows']]!=list(cases):
            raise ValueError('Incomplete level')
        for a,b in zip(ref,v['rows']):
            if any(a[k]!=b[k] for k in ('trace','digest','schedule','provenance')) or b['digest']!=digest(b['trace']):
                raise ValueError('Nonidentical public decision trace')
            if not all(positive(b[k]) for k in ('engine_seconds','wall_seconds','cpu_seconds','peak_rss_kib')):
                raise ValueError('Invalid performance sample')
            if b['trace']['simulations']!=1+sum(x['simulations'] for x in b['trace']['decisions']):
                raise ValueError('Invalid rollout count')
        if len({r['worker_pid'] for r in v['rows']})>level:
            raise ValueError('Worker count mismatch')
    p=d['profile']
    if any(p[k]!=ref[0][k] for k in ('trace','digest','schedule','provenance')) or not p['profile']:
        raise ValueError('Profiler changed trace or missing profile')

def summarize(blocks):
    if [d['block'] for d in blocks]!=[0,1]:raise ValueError('Missing blocks')
    for d in blocks:validate(d)
    refs=[r for d in blocks for r in d['results']['1']['rows']]
    if len({r['trace']['seed'] for r in refs})!=8 or any(r['provenance']!=refs[0]['provenance'] for r in refs):
        raise ValueError('Input mismatch')
    def total(w):return sum(d['results'][str(w)]['wall_seconds'] for d in blocks)
    total_rollouts=sum(r['trace']['simulations'] for r in refs)
    perf={}
    for w in LEVELS:
        rows=[r for d in blocks for r in d['results'][str(w)]['rows']]
        wall=total(w)
        perf[str(w)]=dict(wall_seconds=wall,speedup=total(1)/wall,efficiency=total(1)/wall/w,
            matches_per_hour=len(refs)*3600/wall,rollouts_per_second=total_rollouts/wall,
            worker_cpu_seconds=sum(r['cpu_seconds'] for r in rows),
            peak_worker_rss_kib=max(r['peak_rss_kib'] for r in rows),
            block_speedups=[d['results']['1']['wall_seconds']/d['results'][str(w)]['wall_seconds'] for d in blocks],
            actual_distinct_workers=[len({r['worker_pid'] for r in d['results'][str(w)]['rows']}) for d in blocks])
    return dict(base=BASE,exact_matches=8,matched_executions=24,rollouts_per_level=total_rollouts,
                roots=sum(len(r['trace']['decisions']) for r in refs), performance=perf,
                verdict='AUDIT_COMPLETE',promoted=False,default_changed=False,
                limitations=['Independent matches only; not a single-match latency improvement.',
                  'Eight archived performance cases; no strategic or statistical strength claim.',
                  'RSS is peak per worker, not simultaneous aggregate memory; includes process imports.',
                  'cProfile samples are separate from performance measurements.'],
                profiles=[dict(block=d['block'],top=d['profile']['profile']) for d in blocks],
                runners=[dict(cpu_count=d['cpu_count'],platform=d['platform'],python=d['python']) for d in blocks])

def report():
    d=summarize([json.loads(Path(f'scale474-{i}.json').read_text()) for i in range(2)])
    Path('metrics474.json').write_text(json.dumps(d,allow_nan=False)); print('RESULT474',json.dumps(d,allow_nan=False))

if __name__=='__main__':
    if sys.argv[1]=='report':report()
    else:run(sys.argv[1],int(sys.argv[2]))
