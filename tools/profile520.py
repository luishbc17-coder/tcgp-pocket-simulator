"""Residual hotspot comparison on the exact structural release candidate.

Reuse phase 518 held-out cases for parity and performance only, not tuning.
Execute inside pinned #164 checkout; no production route changes.
"""
import cProfile
import json
import pstats
import sys
from pathlib import Path
from unittest.mock import patch

MODES=('reference','candidate')

def tasks():
    from tools.policy515 import jobs,PHASE
    if PHASE!='518':
        raise ValueError('Expected replication fixture')
    cases=[]
    for cohort in (0,1):
        for opp in (0,1):
            for leg in (0,1):
                worker=cohort*16+4*opp+(opp^leg)
                rows=list(jobs(worker))
                task=rows[2*opp+leg]
                if task[:2]!=(cohort,opp):
                    raise ValueError('Schedule identity')
                cases.append(task)
    return cases

def compare(args,mode):
    from tools.structural504 import compare as measure
    from checkpoint_trial_backend import run_checkpoint_trial,select_structural_trial
    row=measure(args,mode,routed=True)
    # Unprofiled time and RSS above. Profile separately, without the
    # benchmark digest observer; require exact public result equality.
    fn=run_checkpoint_trial if mode=='reference' else select_structural_trial
    prof=cProfile.Profile()
    trial=prof.runcall(fn,args)
    trial.pop('elapsed_seconds')
    if mode=='candidate' and trial.pop('backend')['used']!='structural':
        raise ValueError('Fallback during profile')
    if trial!=row['trace']:
        raise ValueError('Profile changed result')
    stats=pstats.Stats(prof)
    row['profile_total_seconds']=stats.total_tt
    row['profile']=[dict(file=Path(f).name,line=l,function=n,calls=nc,self_seconds=tt,cumulative_seconds=ct)
        for (f,l,n),(cc,nc,tt,ct,_) in sorted(stats.stats.items(),key=lambda x:x[1][2],reverse=True)[:40]]
    return row

def run(path,case,mode):
    from tools import experiment434
    if mode not in MODES:raise ValueError('Invalid mode')
    task=tasks()[case]
    with patch.object(experiment434,'jobs',lambda _:iter([task])),patch.object(experiment434,'compare',lambda args:compare(args,mode)):
        experiment434.run(path,str(case))
    Path(f'hybrid434-{case}.json').rename(f'profile520-{case}-{mode}.json')

def report():
    from tools.structural504 import validate_pair
    rows=[];provenance=None
    for case,task in enumerate(tasks()):
        pair=[]
        for mode in MODES:
            d=json.loads(Path(f'profile520-{case}-{mode}.json').read_text())
            ident={k:d[k] for k in ('reference','main_sha','rule_sha','panels','train')}
            if provenance is not None and ident!=provenance:raise ValueError('Provenance mismatch')
            provenance=ident
            row,=d['rows']
            if not row['profile'] or row['profile_total_seconds']<=0:raise ValueError('Missing profile')
            pair.append(row)
        validate_pair(*pair,task)
        rows.append(pair)
    def aggregate(mode):
        totals={}
        for pair in rows:
            r=pair[mode]
            for f in r['profile']:
                key=(f['file'],f['line'],f['function'])
                item=totals.setdefault(key,dict(file=f['file'],line=f['line'],function=f['function'],calls=0,self_seconds=0,cumulative_seconds=0,profiles_present=0))
                for k in ('calls','self_seconds','cumulative_seconds'):item[k]+=f[k]
                item['profiles_present']+=1
        return sorted(totals.values(),key=lambda x:-x['self_seconds'])[:20]
    def total(mode,key):return sum(p[mode][key] for p in rows)
    out=dict(cases=len(rows),exact_branches=total(0,'branches'),wall_speedup=total(0,'wall_seconds')/total(1,'wall_seconds'),
        reference_seconds=total(0,'wall_seconds'),candidate_seconds=total(1,'wall_seconds'),
        cpu_ratio=total(1,'cpu_seconds')/total(0,'cpu_seconds'),
        rss_ratio=total(1,'peak_rss_kib')/total(0,'peak_rss_kib'),
        per_case_rss_ratios=[b['peak_rss_kib']/a['peak_rss_kib'] for a,b in rows],
        profiles={m:dict(total_seconds=total(i,'profile_total_seconds'),top=aggregate(i)) for i,m in enumerate(MODES)},
        verdict='PROFILE_ONLY_NO_PROMOTION',
        limitations=['Reuse phase 518 seeds for parity only; no new quality claim.',
            'Aggregated top-40 self-time functions are lower bounds, not a complete profile.',
            'Profiling repeat excluded from wall/CPU performance benchmark.',
            'Pinned #164 release candidate not merged; no new native code.'])
    Path('metrics520.json').write_text(json.dumps(out,allow_nan=False))
    print('PROFILE520',json.dumps(out,allow_nan=False))

if __name__=='__main__':
    if sys.argv[1]=='report':report()
    elif sys.argv[1]=='schedule':
        rows=tasks()
        if len(rows)!=8 or len(set(rows))!=8 or len({r[4] for r in rows})!=8:raise ValueError('Schedule')
        print(rows)
    else:run(sys.argv[1],int(sys.argv[2]),sys.argv[3])
