"""Prospective live hybrid comparison, independent seeds and same-state audits."""
import json
from pathlib import Path
from statistics import mean
from tools.analysis389 import jobs as old_jobs
from tools.analysis429 import (shadow,gate as shadow_gate,switch,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH,assert_frozen,panels)
from tools.analysis414 import (validate as validate414,stats as stats414,coverage,EXPANDED_CAP,TACTICAL,
    MAX_OPTIONS,ROLLOUTS_PER_ACTION,CONFIRM)
from tools.analysis379 import ci,valid_terminal,validate_eval,pick
from tools.rolling404 import MATCHED
from tools.guarded379 import guard,SELECT,TRAIN
from tools.teacher350 import SCORE,KINDS
from tools.hybrid434 import HYBRID_PER_ACTION
WORKERS=80
N=160
START=765_000_000
MAX_BUDGET=N*(3+4*MAX_OPTIONS*ROLLOUTS_PER_ACTION+EXPANDED_CAP*(
    2*MAX_OPTIONS*HYBRID_PER_ACTION+5*CONFIRM))

def jobs(w):
    if not 0<=w<WORKERS:raise ValueError('Worker')
    g=w//2;offsets=((0,3),(1,2),(4,7),(5,6))[(g+3)%4]
    rows=[(p,o,i,j,off) for p,o,i,j,_,off in old_jobs(g) if off in offsets]
    if len(rows)!=4:raise ValueError('Schedule')
    for k,(p,o,i,j,off) in enumerate(rows[(w%2)*2:(w%2+1)*2]):yield p,o,i,j,START+w*2+k,off

def verify_runtime(r):
    a=r['frozen_anchors'];h=r['frozen_hooks'];valid_terminal(r['frozen'])
    if len(a)>EXPANDED_CAP or [v['ordinal'] for v in h]!=sorted(set(v['ordinal'] for v in h)):
        raise ValueError('Frozen trace cap')
    if [(x['ordinal'],x['turn'],x['kind'],len(x['legal'])) for x in a]!=[(x['ordinal'],x['turn'],x['kind'],x['options']) for x in h if x['status']=='root']:
        raise ValueError('Frozen hook accounting')
    if sum(x['suffix_nodes'] for x in a)!=sum(x['status']=='suffix' for x in h):raise ValueError('Frozen suffix accounting')
    seen={};previous=-1
    for x in a:
        n=len(x['legal']);cat=x['kind'] if x['kind'] in TACTICAL else 'general';prior=seen.setdefault(x['turn'],set())
        if (cat in prior or x['same_turn']!=bool(prior) or not 2<=n<=MAX_OPTIONS or x['prefix_records']<=previous or
            len(x['flat_means'])!=n or pick(x['flat_means'],x['base'])!=x['flat'] or
            len(x['plan_selection'])!=n or any(len(v)!=SELECT for v in x['plan_selection']) or
            guard(x['plan_selection'],x['flat'])!=(x['root'],x['bounds']) or len(x['root_visits'])!=n or
            any(c!=TRAIN or not 0<=v<=c for c,v in x['root_visits']) or x['confirmation'] or
            not 0<=x['suffix_changes']<=x['suffix_nodes']<=2 or x['simulations']!=n*ROLLOUTS_PER_ACTION):raise ValueError('Frozen runtime trace')
        prior.add(cat);previous=x['prefix_records']
    if r['frozen_rollouts']!=1+sum(x['simulations'] for x in a):raise ValueError('Frozen runtime budget')

def validate(r):
    validate414(r);verify_runtime(r);total=0
    for a in r['anchors']:
        sw=switch(a);m=a['equal_control'];x=a['full_plain'];n=len(a['legal'])
        if a['live_method']!=('ordinary' if sw else 'planned') or a['live_root']!=(m['root'] if sw else a['root']):
            raise ValueError('Live selector mismatch')
        if sw and a['suffix_nodes']:raise ValueError('Ordinary suffix not disabled')
        vals=x['selection']
        if (len(vals)!=n or any(len(v)!=2*MATCHED or v[:MATCHED]!=m['selection'][i] for i,v in enumerate(vals)) or
            guard(vals,a['flat'])!=(x['root'],x['bounds']) or len(x['confirmation'])!=CONFIRM or x['simulations']!=n*MATCHED+CONFIRM):
            raise ValueError('Full-budget ordinary control')
        for v in x['confirmation']:validate_eval(v)
        total+=x['simulations']
    if total!=r['extra_rollouts']:raise ValueError('Extra budget accounting')
    if not any(x['live_method']=='ordinary' for x in r['anchors']):
        # With zero switches there is no policy divergence at any checkpoint.
        if r['expanded']!=r['frozen'] or r['hooks']!=r['frozen_hooks'] or len(r['anchors'])!=len(r['frozen_anchors']):raise ValueError('No-switch divergence')
        for a,b in zip(r['anchors'],r['frozen_anchors']):
            if any(a[k]!=v for k,v in b.items() if k not in ('confirmation','simulations')):raise ValueError('No-switch root parity')

def full_group(rows,predicate=lambda i,a:i>0):
    groups=[];all_=[]
    for r in rows:
        rr=[]
        for i,a in enumerate(r['anchors']):
            if not predicate(i,a):continue
            chosen=a['equal_control']['confirmation'] if a['live_method']=='ordinary' else [x['plan'] for x in a['confirmation']]
            control=a['full_plain']['confirmation'];d=mean(SCORE[v['outcome']]-SCORE[u['outcome']] for v,u in zip(chosen,control));rr.append(d)
        if rr:groups.append(mean(rr));all_.extend(rr)
    return dict(states=len(all_),games=len(groups),delta=mean(groups) if groups else None,ci95=ci(groups) if groups else None,
        better=sum(x>=.10 for x in all_),worse=sum(x<=-.10 for x in all_))

def stats(rows):
    for r in rows:validate(r)
    old=stats414(rows);s=shadow(rows);full=full_group(rows);actual=[SCORE[r['expanded']['outcome']]-SCORE[r['frozen']['outcome']] for r in rows]
    out=dict(base=old,shadow=s,full_budget=full,full_by_kind={k:full_group(rows,lambda i,a:i>0 and a['kind']==k) for k in KINDS},
        full_after_four=full_group(rows,lambda i,a:i>=4),frozen_coverage=coverage(rows,'frozen_hooks'),
        wins=dict(hybrid=old['wins']['expanded'],four=old['wins']['four'],frozen=sum(r['frozen']['outcome']=='left' for r in rows)),
        vs_frozen_actual=mean(actual),vs_frozen_actual_ci95=ci(actual),
        same_actual_result=full_group([r for r in rows if r['expanded']['outcome']==r['frozen']['outcome']]),
        simulations=old['simulations']+sum(r['extra_rollouts']+r['frozen_rollouts'] for r in rows),
        runtime_hybrid=sum(1+sum(len(a['legal'])*HYBRID_PER_ACTION for a in r['anchors']) for r in rows),
        runtime_frozen=sum(r['frozen_rollouts'] for r in rows),runtime_four=old['runtime_four'])
    return out

def gate(q,cohorts):
    prior=shadow_gate(q['shadow'],{k:v['shadow'] for k,v in cohorts.items()},q['base'],{k:v['base'] for k,v in cohorts.items()})
    f=q['full_budget'];ci_=f['ci95'];actual=q['vs_frozen_actual_ci95'];parts=[f,q['full_after_four'],*q['full_by_kind'].values()]
    harm=prior['harm'] or bool(actual and actual[1]<0) or bool(q['base']['actual_ci95'] and q['base']['actual_ci95'][1]<0) or any(v['states']>=20 and v['ci95'] and v['ci95'][1]<0 for v in parts)
    # At equal TOTAL compute we require a nonnegative estimate and a lower
    # interval above -0.5pp; no superiority claim unless lower bound > 0.
    cost_gate=bool(ci_ and f['delta']>=0 and ci_[0]>-.005 and all(v['full_budget']['delta'] is not None and v['full_budget']['delta']>=-.005 for v in cohorts.values()))
    signal=bool(prior['signal'] and cost_gate)
    return dict(signal=signal,harm=harm,coverage_gate=prior['coverage_gate'],equal_total_budget_gate=cost_gate,
        verdict='READY_FOR_HYBRID_RUNTIME_PARITY' if signal and not harm else 'NO_GO_OR_INCONCLUSIVE',promoted=False)

def report():
    assert_frozen();rows=[];by=[[],[]];panel=train=None
    for w in range(WORKERS):
        d=json.loads(Path(f'hybrid434-{w}.json').read_text())
        if (d['main_sha']!=MAIN_SHA or d['reference']!=NEURAL195_SHA or d['rule_sha']!=FROZEN_HASH
            or [len(set(p)) for p in d['panels']]!=[40,12] or len(set(d['train']))!=96
            or set(d['panels'][0])&set(d['panels'][1]) or set(sum(d['panels'],[]))&set(d['train'])
            or (w and (d['panels']!=panel or d['train']!=train))):raise ValueError('Provenance')
        panel,train=d['panels'],d['train'];schedule=[list(t) for t in jobs(w)]
        if [r['schedule'] for r in d['rows']]!=schedule or [r['seed'] for r in d['rows']]!=[t[4] for t in schedule]:raise ValueError('Schedule')
        for r in d['rows']:by[r['schedule'][0]].append(r)
        rows.extend(d['rows'])
    if len(rows)!=N or len({r['seed'] for r in rows})!=N:raise ValueError('Game count')
    q=stats(rows);cohorts={k:stats(v) for k,v in zip(('prior_panel','disjoint_panel'),by)}
    out=dict(overall=q,cohorts=cohorts,**gate(q,cohorts),games=N,seed_start=START,simulations=q['simulations'],max_simulations=MAX_BUDGET,
        hybrid_per_action=HYBRID_PER_ACTION,main_sha=MAIN_SHA,approved_shadow_run=52819824582,api_calls=0,fit_on_fresh_seeds=False,
        limitations=['Live hybrid, frozen expanded and published four-root policy run on the same seeds.',
            'Independent confirmation at actual hybrid checkpoints, not exact optimal play or all legal actions.',
            '312 total rollout budget per candidate action, full ordinary control uses the same total per action, not same wall time.',
            'No default or production promotion, runtime parity and UI validation required.'])
    if out['simulations']>MAX_BUDGET:raise ValueError('Budget')
    Path('metrics434.json').write_text(json.dumps(out,allow_nan=False))
    brief=lambda v:{k:v[k] for k in ('shadow','full_budget','full_by_kind','wins','vs_frozen_actual','vs_frozen_actual_ci95','runtime_hybrid','runtime_frozen','runtime_four','simulations')}
    print('RESULT434',json.dumps({**out,'overall':brief(q),'cohorts':{k:brief(v) for k,v in cohorts.items()}},allow_nan=False))
if __name__=='__main__':report()
