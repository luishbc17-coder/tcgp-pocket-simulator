"""Summarize exact live search equivalence and net speed."""
import json
from collections import Counter
from pathlib import Path
from tools.live454 import INDICES
from tools.profile444 import SEEDS
from tools.analysis434 import jobs,START,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH

def summarize(rows):
    counts=Counter()
    for r in rows:
        if not r['exact'] or min(r['full_seconds'],r['restored_seconds'])<=0 or not 0<=r['capture_seconds']<=r['restored_seconds']:
            raise ValueError('Parity and timing')
        if sum(r['counts'].get(k,0) for k in ('ordinary','training','frozen','carry'))!=r['rollouts']:raise ValueError('Accounting')
        counts.update(r['counts'])
    total=sum(r['rollouts'] for r in rows);full=sum(r['full_seconds'] for r in rows);restored=sum(r['restored_seconds'] for r in rows)
    speed=full/restored
    approved=(len(rows)==len(INDICES) and total>=1000 and min(counts[k] for k in ('training','frozen','carry','same_turn_prefix','later_turn'))>0
        and counts['hits']>0 and speed>=1.15)
    return dict(cases=rows,rollouts=total,counts=dict(counts),roots=sum(r['roots'] for r in rows),
        full_seconds=full,restored_seconds=restored,capture_seconds=sum(r['capture_seconds'] for r in rows),
        speedup=speed,savings=1-restored/full,verdict='READY_FOR_FRESH_REPLICATION' if approved else 'NO_GO_OR_INCONCLUSIVE',
        promoted=False,limitations=['Four archived diagnostic cases, exact full hybrid budget and all roots; not an independent quality holdout.',
             'Capture, restore, validation and branch tracing included in measured elapsed time.',
             'No evaluation policy, engine or production settings changed.'])
def report():
    rows=[];panel=train=None
    for index in INDICES:
        d=json.loads(Path(f'live454-{index}.json').read_text());seed=SEEDS[index]
        expected=[t for t in jobs((seed-START)//2) if t[4]==seed]
        if (d['main_sha']!=MAIN_SHA or d['reference']!=NEURAL195_SHA or d['rule_sha']!=FROZEN_HASH or
            (rows and (d['panels']!=panel or d['train']!=train)) or len(d['rows'])!=1 or
            len(expected)!=1 or d['rows'][0]['schedule']!=list(expected[0]) or d['rows'][0]['seed']!=seed):
            raise ValueError('Provenance')
        panel,train=d['panels'],d['train'];rows.extend(d['rows'])
    result=summarize(rows);Path('metrics454.json').write_text(json.dumps(result,allow_nan=False))
    print('RESULT454',json.dumps(result,allow_nan=False))
if __name__=='__main__':report()
