"""Exact state parity and measured speed on diagnostic checkpoints."""
import json
from pathlib import Path
from statistics import median
from tools.profile444 import SEEDS
from tools.analysis434 import jobs,START,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH

def summarize(rows,capture=0.):
    if not rows:return dict(pairs=0)
    full=sum(r['full_seconds'] for r in rows);restored=sum(r['restored_seconds'] for r in rows)
    if full<=0 or restored<=0 or any(not r['exact'] or r['full_seconds']<=0 or r['restored_seconds']<=0 for r in rows):raise ValueError('Parity/timing')
    return dict(pairs=len(rows),exact=sum(r['exact'] for r in rows),full_seconds=full,restored_seconds=restored,capture_seconds=capture,
        speedup=full/restored,speedup_including_capture=full/(restored+capture),savings=1-(restored+capture)/full,
        median_pair_ratio=median(r['full_seconds']/r['restored_seconds'] for r in rows))

def report():
    rows=[];cases=[];panel=train=None;capture=0.;changed=0
    for i,seed in enumerate(SEEDS):
        d=json.loads(Path(f'checkpoint449-{i}.json').read_text())
        if (d['main_sha']!=MAIN_SHA or d['reference']!=NEURAL195_SHA or d['rule_sha']!=FROZEN_HASH or
            (i and (d['panels']!=panel or d['train']!=train)) or len(d['rows'])!=1):raise ValueError('Provenance')
        panel,train=d['panels'],d['train'];r=d['rows'][0];expected=[t for t in jobs((seed-START)//2) if t[4]==seed]
        if len(expected)!=1 or r['schedule']!=list(expected[0]) or r['seed']!=seed:raise ValueError('Schedule')
        rr=r['rows'];caps=r['captures'];keys={(x['intervened'],x['checkpoint'],x['action'],x['world_id']) for x in rr}
        if len(keys)!=len(rr) or r['parity']!=len(rr) or len(caps)!=2 or [x['intervened'] for x in caps]!=[False,True] or caps[0]['changes']:
            raise ValueError('Missing/duplicate checkpoint tests')
        for variant in (False,True):
            k=[x for x in keys if x[0]==variant];cps={x[1] for x in k}
            if cps!=set(range(len(cps))) or set(k)!={(variant,p,a,w) for p in cps for a in (0,1) for w in range(6)}:raise ValueError('Incomplete checkpoint worlds')
        c=sum(x['seconds'] for x in caps);capture+=c;changed+=caps[1]['changes'];rows.extend(rr)
        cases.append(dict(seed=seed,**summarize(rr,c)))
    q=summarize(rows,capture);by_turn={k:summarize([r for r in rows if f(r['turn'])]) for k,f in [('early',lambda t:t<=4),('middle',lambda t:4<t<=10),('late',lambda t:t>10)]}
    prior=sum(r['prior_actions']>0 for r in rows);within=sum(r['ordinal']>r['start_ordinal']+1 for r in rows)
    approved=q['pairs']>=360 and prior>=40 and within>=40 and q['exact']==q['pairs'] and q['speedup_including_capture']>=1.15
    out=dict(overall=q,by_turn=by_turn,cases=cases,prior_action_pairs=prior,within_turn_pairs=within,changed_scout_actions=changed,
        verdict='READY_FOR_PLANNED_SUFFIX_AND_LIVE_PARITY' if approved else 'NO_GO_OR_INCONCLUSIVE',promoted=False,
        limitations=['Ordinary rollout prototype only, tested on archived cost-stratified diagnostic cases and deliberate prior interventions.',
          'Capture cost includes all own turns, even turns not selected as test checkpoints.',
          'Exact target snapshot/RNG, final full snapshot/RNG, and outcome/horizons checked; planned tree and carry parity still required.',
          'No change to engine, evaluator, production or quality threshold.'])
    Path('metrics449.json').write_text(json.dumps(out,allow_nan=False));print('RESULT449',json.dumps(out,allow_nan=False))
if __name__=='__main__':report()
