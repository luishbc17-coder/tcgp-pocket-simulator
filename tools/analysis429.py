"""Prospective shadow fallback at the same frozen expanded checkpoints.

Select ordinary continuation only if paired selection-world evidence favors it.
Confirmation worlds are never consulted by this selector. No actual policy edits.
"""
import json
from collections import Counter
from pathlib import Path
from statistics import mean,stdev,NormalDist
from math import sqrt
from tools.analysis389 import jobs as old_jobs
from tools.analysis424 import WORKERS,N,MAX_BUDGET,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH,assert_frozen,panels
from tools.analysis414 import stats,EXPANDED_CAP
from tools.analysis379 import ci
from tools.teacher350 import SCORE,KINDS
from tools.guarded379 import SELECT
START=753_000_000
Z=NormalDist().inv_cdf(.95)

def jobs(w):
    if not 0<=w<WORKERS:raise ValueError('Worker')
    offsets=((0,3),(1,2),(4,7),(5,6))[(w+2)%4];k=0
    for p,o,i,j,_,off in old_jobs(w):
        if off in offsets:
            yield p,o,i,j,START+w*4+k,off;k+=1
    if k!=4:raise ValueError('Schedule')

def select_ordinary(planned,ordinary):
    if len(planned)!=SELECT or len(ordinary)!=SELECT:raise ValueError('Paired selection worlds')
    d=[SCORE[b]-SCORE[a] for a,b in zip(planned,ordinary)]
    return mean(d)-Z*stdev(d)/sqrt(SELECT)>0

def switch(a):
    m=a['equal_control'];return select_ordinary(a['plan_selection'][a['root']],m['selection'][m['root']][-SELECT:])

def measurement(a):
    switched=switch(a);m=a['equal_control']
    plan=[SCORE[v['plan']['outcome']] for v in a['confirmation']]
    flat=[SCORE[v['outcome']] for v in m['confirmation']]
    carry=[SCORE[v['carry']['outcome']] for v in a['confirmation']]
    value=flat if switched else plan
    return dict(switched=int(switched),changed_action=int(switched and a['root']!=m['root']),
      delta=mean(v-u for v,u in zip(value,plan)),vs_plain=mean(v-u for v,u in zip(value,flat)),
      vs_carry=mean(v-u for v,u in zip(value,carry)),
      better=int(mean(v-u for v,u in zip(value,plan))>=.10),worse=int(mean(v-u for v,u in zip(value,plan))<=-.10))

def group(rows,predicate=lambda i,a:i>0):
    groups=[[measurement(a) for i,a in enumerate(r['anchors']) if predicate(i,a)] for r in rows]
    groups=[g for g in groups if g];samples=[x for g in groups for x in g]
    out=dict(states=len(samples),games=len(groups))
    for key in ('switched','changed_action','better','worse'):out[key]=sum(v[key] for v in samples)
    for key in ('delta','vs_plain','vs_carry'):
        v=[mean(x[key] for x in g) for g in groups]
        out[key]=mean(v) if v else None;out[key+'_ci95']=ci(v) if v else None
    return out

def shadow(rows):
    return dict(later=group(rows),all_roots=group(rows,lambda i,a:True),
       after_four=group(rows,lambda i,a:i>=4),same_turn=group(rows,lambda i,a:a['same_turn']),
       by_kind={k:group(rows,lambda i,a:i>0 and a['kind']==k) for k in KINDS})

def gate(q,cohorts,base,base_cohorts):
    a=q['later'];parts=[q['same_turn'],q['after_four'],*q['by_kind'].values()]
    harm=any(v['states']>=20 and v['delta_ci95'] and v['delta_ci95'][1]<0 for v in parts)
    coverage=all(v['expanded']['turn_rate'] is not None and v['expanded']['turn_rate']>=.90 and
      v['expanded']['evaluated_rate'] is not None and v['expanded']['evaluated_rate']>=.90 for v in [base,*base_cohorts.values()])
    signal=bool(coverage and a['games']>=100 and a['states']>=1000 and a['switched']>=25 and
        a['delta']>=.0015 and a['delta_ci95'][0]>0 and a['vs_plain']>=.005 and
        a['vs_plain_ci95'][0]>0 and a['vs_carry']>=.005 and a['vs_carry_ci95'][0]>0 and
        all(v['later']['delta'] is not None and v['later']['delta']>=0 and v['later']['vs_plain']>=0 for v in cohorts.values()))
    return dict(signal=signal,harm=harm,coverage_gate=coverage,
        verdict='READY_FOR_LIVE_HYBRID_EXPERIMENT' if signal and not harm else 'NO_GO_OR_INCONCLUSIVE',promoted=False)

def report():
    assert_frozen();rows=[];by=[[],[]];panel=train=None
    for w in range(WORKERS):
        d=json.loads(Path(f'expanded429-{w}.json').read_text())
        if (d['main_sha']!=MAIN_SHA or d['reference']!=NEURAL195_SHA or d['rule_sha']!=FROZEN_HASH
            or [len(set(p)) for p in d['panels']]!=[40,12] or len(set(d['train']))!=96
            or set(d['panels'][0])&set(d['panels'][1]) or set(sum(d['panels'],[]))&set(d['train'])
            or (w and (d['panels']!=panel or d['train']!=train))):raise ValueError('Provenance')
        panel,train=d['panels'],d['train'];schedule=[list(t) for t in jobs(w)]
        if [r['schedule'] for r in d['rows']]!=schedule or [r['seed'] for r in d['rows']]!=[t[4] for t in schedule]:raise ValueError('Schedule')
        for r in d['rows']:by[r['schedule'][0]].append(r)
        rows.extend(d['rows'])
    if len(rows)!=N or len({r['seed'] for r in rows})!=N:raise ValueError('Game count')
    names=('prior_panel','disjoint_panel');base=stats(rows);base_cohorts={k:stats(v) for k,v in zip(names,by)}
    overall=shadow(rows);cohorts={k:shadow(v) for k,v in zip(names,by)}
    out=dict(overall=overall,cohorts=cohorts,base=base,**gate(overall,cohorts,base,base_cohorts),games=N,
       seed_start=START,simulations=base['simulations'],max_simulations=MAX_BUDGET,main_sha=MAIN_SHA,
       frozen_replication_run=52751589929,development_only_run=52751589929,api_calls=0,fit_on_fresh_seeds=False,
       limitations=['Shadow choices at frozen expanded trajectories only; no hybrid actual match results.',
        'Selection screening uses paired 96 worlds, confirmation uses disjoint 64 worlds. Not an exact confidence guarantee.',
        'Hybrid sees both search outputs, so comparison to either alone is not equal total runtime budget.',
        'Only audited safe hooks; no release or policy change. Prospective live comparison required.'])
    if out['simulations']>MAX_BUDGET:raise ValueError('Budget')
    Path('metrics429.json').write_text(json.dumps(out,allow_nan=False))
    print('RESULT429',json.dumps({k:v for k,v in out.items() if k!='base'},allow_nan=False))
if __name__=='__main__':report()
