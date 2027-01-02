"""Frozen paired policy pilot. Research only; no production imports."""
import cProfile
import hashlib
import json
import math
import os
import pstats
import random
import resource
import sys
from pathlib import Path
from statistics import mean
from time import perf_counter, process_time
from unittest.mock import patch

PHASE = os.getenv('POLICY_PHASE','515')
if PHASE not in ('515','518'):
    raise ValueError('Unknown benchmark phase')
START = 817_000_000 if PHASE=='515' else 827_000_000
WORKERS = 16 if PHASE=='515' else 32
PREFIX = f'policy{PHASE}'
MODES = ('reference', 'neural195', 'mobility_ablation', 'ismcts4')
OUTCOMES = {'left': 1.0, 'draw': .5, 'right': 0.0}

def jobs(worker):
    if not 0 <= worker < WORKERS:
        raise ValueError('worker')
    cohort, k = divmod(worker, WORKERS//2)
    size = (40, 12)[cohort]
    rng = random.Random(51501 + cohort)
    pool = [(i,j) for i in range(size) for j in range(i+1,size)]
    pilot = rng.sample(pool,8)
    pairs = pilot if PHASE=='515' else random.Random(51801+cohort).sample([p for p in pool if p not in pilot],16)
    i,j = pairs[k]
    if k % 2:
        i,j = j,i
    for opp in (0,1):
        for leg in (0,1):
            # Balanced seats and starter, independent RNG per leg; same seed
            # in all policy arms of one case, not between rival strata.
            offset = (k % 2) + 2*leg
            yield cohort,opp,i,j,START+worker*4+opp*2+leg,offset

def plain(args, policy):
    from tools.teacher350 import terminal
    _,rival,decks,zones,lines,seed,offset,battle,_ = args
    side = offset//2
    first = side if offset%2 == 0 else 1-side
    ds = decks[::-1] if side else decks
    zs = zones[::-1] if side else zones
    agents = [rival(lines),rival(lines)]
    agents[side] = policy(lines)
    for agent,deck in zip(agents,ds):
        if hasattr(agent,'configure_own_deck'):
            agent.configure_own_deck(deck)
    opens = tuple(getattr(a,'select_opening',None) for a in agents)
    kwargs = dict(opening_selectors=opens) if any(opens) else {}
    b = battle(*ds,*zs,seed=seed,force_first=first,collect_trace=False,**kwargs)
    while not b.finished:
        agents[b.current].play_turn(b)
    return dict(result=terminal(b,side),decisions=[],simulations=1)

def compare(args):
    from checkpoint_trial_backend import run_checkpoint_trial
    from batch_runner import MODE_AGENTS
    functions = {
        'reference': lambda: plain(args,args[1]),
        'neural195': lambda: plain(args,args[0]),
        'mobility_ablation': lambda: plain(args,MODE_AGENTS['ablation_m']),
        'ismcts4': lambda: run_checkpoint_trial(args),
    }
    order = list(MODES)
    k = (args[5]-START)//4 % len(order)
    order = order[k:]+order[:k]
    if (args[5]-START)%2:
        order.reverse()
    arms = {}
    for mode in order:
        t,c = perf_counter(),process_time()
        raw = functions[mode]()
        wall,cpu = perf_counter()-t,process_time()-c
        raw.pop('elapsed_seconds',None)
        arms[mode] = dict(trace=raw,wall_seconds=wall,cpu_seconds=cpu)
    # Separate un-timed profile, one case in each cohort, trace parity enforced.
    profile = []
    if args[5] in (START,START+WORKERS*2):
        prof=cProfile.Profile()
        out=prof.runcall(functions['ismcts4'])
        out.pop('elapsed_seconds',None)
        if out != arms['ismcts4']['trace']:
            raise ValueError('Profile trace changed')
        stats=pstats.Stats(prof).stats
        for (file,line,func),(cc,nc,tt,ct,_) in sorted(stats.items(),key=lambda x:x[1][2],reverse=True)[:40]:
            profile.append(dict(file=Path(file).name,line=line,function=func,calls=nc,self_seconds=tt,cumulative_seconds=ct))
    return dict(seed=args[5],arms=arms,profile=profile,process_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)

def validate(row,task):
    if row['schedule'] != list(task) or row['seed'] != task[4] or set(row['arms']) != set(MODES):
        raise ValueError('Pair identity')
    for mode,arm in row['arms'].items():
        if not all(math.isfinite(arm[k]) and arm[k]>0 for k in ('wall_seconds','cpu_seconds')):
            raise ValueError('timing')
        t=arm['trace']
        r=t['result']
        if r['outcome'] not in OUTCOMES or not all(type(r[k]) is int for k in ('points','energy','turn')):
            raise ValueError('terminal')
        if mode=='ismcts4':
            if t['seed']!=task[4] or len(t['decisions'])>4 or t['simulations']!=1+sum(x['simulations'] for x in t['decisions']):
                raise ValueError('search budget')
        elif t['simulations']!=1 or t['decisions']:
            raise ValueError('plain arm budget')

def summarize(rows,mode):
    def outcome(row,m):return OUTCOMES[row['arms'][m]['trace']['result']['outcome']]
    ds=[outcome(r,mode)-outcome(r,'reference') for r in rows]
    clusters={}
    for r,d in zip(rows,ds):
        p,_,i,j,_,_=r['schedule']
        clusters.setdefault((p,i,j),[]).append(d)
    vals=[mean(v) for v in clusters.values()]
    rng=random.Random(51502)
    bs=sorted(mean(rng.choices(vals,k=len(vals))) for _ in range(10000))
    secs=[r['arms'][mode]['wall_seconds'] for r in rows]
    points=[r['arms'][mode]['trace']['result']['points']-r['arms']['reference']['trace']['result']['points'] for r in rows]
    return dict(n=len(rows),matchups=len(vals),score=mean(outcome(r,mode) for r in rows),
        baseline_score=mean(outcome(r,'reference') for r in rows),delta_pp=100*mean(ds),
        cluster_bootstrap_95_pp=[100*bs[250],100*bs[9749]],
        wins=sum(outcome(r,mode)==1 for r in rows),draws=sum(outcome(r,mode)==.5 for r in rows),
        gains=sum(d>0 for d in ds),losses=sum(d<0 for d in ds),
        mean_point_delta=mean(points),mean_seconds=mean(secs),max_seconds=max(secs),
        wall_ratio=sum(secs)/sum(r['arms']['reference']['wall_seconds'] for r in rows),
        cpu_seconds=sum(r['arms'][mode]['cpu_seconds'] for r in rows),
        roots=sum(len(r['arms'][mode]['trace']['decisions']) for r in rows),
        root_changes=sum(x['root']!=x['base'] for r in rows for x in r['arms'][mode]['trace']['decisions']),
        rollouts=sum(r['arms'][mode]['trace']['simulations'] for r in rows))

def run(path,worker):
    from tools import experiment434
    with patch.object(experiment434,'jobs',jobs),patch.object(experiment434,'compare',compare):
        experiment434.run(path,str(worker))
    Path(f'hybrid434-{worker}.json').rename(f'{PREFIX}-{worker}.json')

def report():
    allrows=[];provenance=None
    for worker in range(WORKERS):
        d=json.loads(Path(f'{PREFIX}-{worker}.json').read_text())
        ident={k:d[k] for k in ('reference','main_sha','rule_sha','panels','train')}
        if provenance is not None and ident!=provenance:
            raise ValueError('Provenance')
        provenance=ident
        if len(d['rows'])!=4:
            raise ValueError('Incomplete worker')
        for row,task in zip(d['rows'],jobs(worker)):
            validate(row,task)
            allrows.append(row)
    if len({r['seed'] for r in allrows})!=WORKERS*4:
        raise ValueError('Seed duplication')
    p,t=provenance['panels'],provenance['train']
    if [len(set(x)) for x in p]!=[40,12] or len(set(t))!=96 or set(p[0])&set(p[1]) or set(p[0]+p[1])&set(t):
        raise ValueError('Holdout collision')
    groups={}
    for idx,name in enumerate(('strategic','planning')):
        rows=[r for r in allrows if r['schedule'][1]==idx]
        groups[name]={m:summarize(rows,m) for m in MODES}
        groups[name]['cohorts']={str(i):{m:summarize([r for r in rows if r['schedule'][0]==i],m) for m in MODES} for i in (0,1)}
    profiles=[dict(seed=r['seed'],hotspots=r['profile']) for r in allrows if r['profile']]
    if len(profiles)!=2:
        raise ValueError('Missing profiles')
    out=dict(groups=groups,profiles=profiles,cases=len(allrows),phase=PHASE,promoted=False,
        verdict='PILOT_ONLY_INDEPENDENT_REPLICATION_REQUIRED',
        limitations=[f'{len(allrows)//2} paired cases per opponent; cluster interval conditional on sampled reusable holdout decks.',
            'Common seeds initialize identical RNG but diverging policies may consume RNG differently.',
            'MobilityOnly is the existing ablation_m, not the previously rejected point-mobility experiment.',
            'Process RSS includes all arms and separate profile; it is not a per-arm memory comparison.',
            'No new rules, weights, model, default, or backend. No automatic promotion.'])
    if PHASE=='518':
        oldrows=[]
        for w in range(16):
            d=json.loads(Path(f'pilot515/policy515-{w}.json').read_text())
            if any(d[k]!=provenance[k] for k in provenance):
                raise ValueError('Frozen fixture/model mismatch with pilot')
            oldrows.extend(d['rows'])
        def matchup(r):
            p,_,i,j,_,_=r['schedule']
            return p,min(i,j),max(i,j)
        if len(oldrows)!=64 or len({matchup(r) for r in oldrows})!=16 or len({matchup(r) for r in allrows})!=32:
            raise ValueError('Incomplete matchup panels')
        if {matchup(r) for r in oldrows}&{matchup(r) for r in allrows} or {r['seed'] for r in oldrows}&{r['seed'] for r in allrows}:
            raise ValueError('Pilot/replication collision')
        # Quality screen only. No product latency, independent deck roster or production promotion.
        oldgroups=json.loads(Path('pilot515/metrics515.json').read_text())['groups']
        out['quality_screen']={}
        for rival in ('strategic','planning'):
            for m in ('ismcts4','neural195','mobility_ablation'):
                a=oldgroups[rival][m];b=groups[rival][m]
                out['quality_screen'][f'{rival}:{m}']=dict(
                    pilot_delta_pp=a['delta_pp'],replication_delta_pp=b['delta_pp'],
                    both_at_least_3pp=min(a['delta_pp'],b['delta_pp'])>=3,
                    both_lower_positive=min(a['cluster_bootstrap_95_pp'][0],b['cluster_bootstrap_95_pp'][0])>0,
                    no_negative_replication_cohort=min(v[m]['delta_pp'] for v in groups[rival]['cohorts'].values())>=0)
        out['verdict']='REPLICATION_REPORTED_NOT_RELEASE'
        out['limitations'].append('New unordered matchup pairs and seeds; same frozen deck cohorts, not unseen deck identities.')
    Path(f'metrics{PHASE}.json').write_text(json.dumps(out,allow_nan=False))
    print(f'POLICY{PHASE}',json.dumps({k:v for k,v in out.items() if k!='profiles'},allow_nan=False))

if __name__=='__main__':
    if sys.argv[1]=='report':report()
    else:run(sys.argv[1],int(sys.argv[2]))
