"""Aggregate frozen archived workload and lightweight profiling by phase."""
import json,sys
from pathlib import Path
from collections import defaultdict
from statistics import mean,median,quantiles,correlation
from tools.profile444 import SEEDS,WORLDS
from tools.analysis434 import jobs,START,N,WORKERS,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH

KEYS=('simulations','control_rollouts','extra_rollouts','frozen_rollouts','four_rollouts')
def historical(rows):
    if len(rows)!=N or len({r['seed'] for r in rows})!=N:raise ValueError('Archive row count')
    times=[r['seconds'] for r in rows];nt=[sum(r[k] for k in KEYS) for r in rows];dup=0;roots=0;duproots=0
    for r in rows:
        for i,a in enumerate(r['anchors']):
            arms=[(a['flat'],[v['flat'] for v in a['confirmation']]),(a['equal_control']['root'],a['equal_control']['confirmation']),
                (a['full_plain']['root'],a['full_plain']['confirmation'])]
            if i==0:arms.append((a['base'],[v['carry'] for v in a['confirmation']]))
            seen={}
            for root,results in arms:
                if root in seen:
                    if seen[root]!=results:raise ValueError('Duplicate arm outcome mismatch')
                    dup+=len(results);duproots+=1
                else:seen[root]=results
            roots+=1
    return dict(games=len(rows),simulations=sum(nt),sum_elapsed_seconds=sum(times),mean_seconds=mean(times),median_seconds=median(times),
        p95_seconds=quantiles(times,n=100,method='inclusive')[94],max_seconds=max(times),rollouts_per_second=sum(nt)/sum(times),
        roots=roots,exact_duplicate_rollouts=dup,duplicate_arms=duproots,duplicate_rate=dup/sum(nt),
        rollout_time_correlation=correlation(nt,times),phases={k:sum(r[k] for r in rows) for k in KEYS})

def summarize(rows):
    cols=('prefix','world','suffix','total');n=len(rows)
    sums={k:sum(x[k] for x in rows) for k in cols}
    if not n:return dict(rollouts=0)
    if any(x['prefix']<0 or x['world']<0 or x['suffix']<0 or abs(x['total']-x['prefix']-x['world']-x['suffix'])>1e-7 for x in rows):raise ValueError('Timing partition')
    return dict(rollouts=n,seconds=sums,prefix_share=sums['prefix']/sums['total'],world_share=sums['world']/sums['total'],suffix_share=sums['suffix']/sums['total'],
        median_rollout_seconds=median(x['total'] for x in rows),max_rollout_seconds=max(x['total'] for x in rows),
        median_root_turn=median(x['turn'] for x in rows),mean_terminal_turn=mean(x['terminal_turn'] for x in rows))

def report():
    raw=[]
    for w in range(WORKERS):
        d=json.loads(Path(f'archive/hybrid434-{w}.json').read_text())
        if [r['schedule'] for r in d['rows']]!=[list(t) for t in jobs(w)]:raise ValueError('Archive schedule')
        raw.extend(d['rows'])
    archive=historical(raw);rs=[];cases=[];func=defaultdict(lambda:[0,0.,0.]);panel=train=None
    for i,seed in enumerate(SEEDS):
        d=json.loads(Path(f'profile444-{i}.json').read_text())
        if (d['main_sha']!=MAIN_SHA or d['reference']!=NEURAL195_SHA or d['rule_sha']!=FROZEN_HASH or
            (i and (d['panels']!=panel or d['train']!=train)) or len(d['rows'])!=1):raise ValueError('Profile provenance')
        panel,train=d['panels'],d['train'];r=d['rows'][0];expected=[t for t in jobs((seed-START)//2) if t[4]==seed]
        if len(expected)!=1 or r['schedule']!=list(expected[0]) or r['seed']!=seed:raise ValueError('Profile schedule')
        rows=r['rows'];n=min(3,r['eligible']);n=2 if r['eligible']==2 else n
        if (r['timed_rollouts']!=n*2*len(WORLDS) or r['profiled_rollouts']!=n or len(rows)!=r['timed_rollouts'] or
            {(x['checkpoint'],x['action'],x['world_id']) for x in rows}!={(p,a,w) for p in range(n) for a in (0,1) for w in WORLDS}):raise ValueError('Profile count')
        rs.extend(rows);cases.append(dict(seed=seed,eligible=r['eligible'],**summarize(rows)))
        for f in r['profile']:
            k=(f['file'],f['line'],f['function']);v=func[k];v[0]+=f['calls'];v[1]+=f['self_seconds'];v[2]+=f['cumulative_seconds']
    if len(rs)<120:raise ValueError('Insufficient diagnostic coverage')
    functions=[dict(file=k[0],line=k[1],function=k[2],calls=v[0],self_seconds=v[1],cumulative_seconds=v[2]) for k,v in func.items()]
    out=dict(archive=archive,profile=summarize(rs),by_checkpoint={str(i):summarize([x for x in rs if x['checkpoint']==i]) for i in range(3)},
        by_turn={k:summarize([x for x in rs if predicate(x['turn'])]) for k,predicate in [('early',lambda t:t<=4),('middle',lambda t:4<t<=10),('late',lambda t:t>10)]},
        cases=cases,top_self=sorted(functions,key=lambda v:v['self_seconds'],reverse=True)[:25],
        top_cumulative=sorted(functions,key=lambda v:v['cumulative_seconds'],reverse=True)[:25],
        limitations=['Archived total elapsed is summed per comparison and is not CPU time.',
          'Profile is ordinary rollout replay from unaltered reference trajectories, not full hybrid policy timing.',
          'Ten archived matchups selected for cost diversity; repeated worlds are diagnostic, not independent quality data.',
          'cProfile statistics measured on separate repeated runs; cumulative times overlap.',
          'Prefix includes agent construction and all replayed turns through information-set sampling; no policy change.'])
    Path('metrics444.json').write_text(json.dumps(out,allow_nan=False));print('RESULT444',json.dumps(out,allow_nan=False))
if __name__=='__main__':report()
