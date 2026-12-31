"""Separate speed/equivalence verdicts, never a quality promotion."""
import json
from collections import Counter
from pathlib import Path
from tools.replicate459 import schedule,N
from tools.analysis434 import MAIN_SHA,NEURAL195_SHA,FROZEN_HASH

def stats(rows,mode):
    counts=Counter();items=[r[mode] for r in rows]
    for r,v in zip(rows,items):
        c=v['counts'];counts.update(c)
        if (v['seed']!=r['seed'] or not v['exact'] or v['full_seconds']<=0 or v['restored_seconds']<=0 or
            not 0<=v['capture_seconds']<=v['restored_seconds'] or
            v['rollouts']!=sum(c.get(k,0) for k in ('ordinary','training','frozen','carry')) or
            not isinstance(v['digest'],str) or len(v['digest'])!=64 or
            (mode=='four' and not v.get('published_adapter_exact'))):
            raise ValueError('Replication parity or accounting')
    full=sum(v['full_seconds'] for v in items);restored=sum(v['restored_seconds'] for v in items)
    return dict(cases=len(rows),rollouts=sum(v['rollouts'] for v in items),roots=sum(v['roots'] for v in items),
        counts=dict(counts),full_seconds=full,restored_seconds=restored,speedup=full/restored,
        savings=1-restored/full,slower_cases=sum(v['restored_seconds']>v['full_seconds'] for v in items),
        later_roots=sum(v['later_roots'] for v in items))

def evaluate(rows,mode):
    overall=stats(rows,mode);groups={f'panel{p}_opponent{o}':stats([r for r in rows if r['schedule'][:2]==[p,o]],mode)
                            for p in (0,1) for o in (0,1)}
    c=overall['counts'];required=['ordinary','training','frozen','hits','later_turn']
    if mode=='hybrid':required+=['carry','same_turn_prefix']
    passes=(len(rows)==N and overall['rollouts']>=1000 and overall['speedup']>=1.15
            and all(c.get(k,0)>0 for k in required)
            and all(g['cases']==2 and g['roots']>0 and g['speedup']>=1 for g in groups.values()))
    return dict(overall=overall,groups=groups,ready=passes,
        verdict=('READY_FOR_FOUR_ROOT_INTEGRATION' if mode=='four' else 'HYBRID_SPEED_REPLICATED') if passes else 'NO_GO_OR_INCONCLUSIVE')

def report():
    rows=[];panel=train=None
    for i,task in enumerate(schedule()):
        d=json.loads(Path(f'replicate459-{i}.json').read_text())
        if (d['main_sha']!=MAIN_SHA or d['reference']!=NEURAL195_SHA or d['rule_sha']!=FROZEN_HASH or
            [len(set(p)) for p in d['panels']]!=[40,12] or len(set(d['train']))!=96 or
            set(d['panels'][0])&set(d['panels'][1]) or set(sum(d['panels'],[]))&set(d['train']) or
            (i and (d['panels']!=panel or d['train']!=train)) or len(d['rows'])!=1 or
            d['rows'][0]['schedule']!=list(task) or d['rows'][0]['seed']!=task[4]):
            raise ValueError('Replication provenance')
        panel,train=d['panels'],d['train'];rows.extend(d['rows'])
    result=dict(hybrid=evaluate(rows,'hybrid'),four=evaluate(rows,'four'),rows=rows,promoted=False,
        limitations=['Eight new seeds, held-out deck panels and two opponent policies. No fitting on these seeds.',
          'Four-root adapter is the existing optional policy; hybrid quality gate remains NO_GO.',
          'End-to-end branch and root parity; no new claim of strategic superiority.'])
    Path('metrics459.json').write_text(json.dumps(result,allow_nan=False))
    print('RESULT459',json.dumps({k:v for k,v in result.items() if k!='rows'},allow_nan=False))
if __name__=='__main__':report()
