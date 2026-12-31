"""Combine the six original artifacts with exactly two recovered cases.

Independent per-mode verdicts let the optional app policy proceed to
integration validation without waiting on the slower experimental hybrid.
"""
import json,sys
from pathlib import Path
from tools.analysis459 import evaluate
from tools.analysis434 import MAIN_SHA,NEURAL195_SHA,FROZEN_HASH
from tools.replicate459 import schedule
from tools.recovery464 import MISSING,MODES,ARCHIVE_RUN

def report(mode,old=Path('old'),new=Path('new')):
    if mode not in MODES:raise ValueError('Mode')
    rows=[];panel=train=None
    for i,task in enumerate(schedule()):
        path=new/f'recovery464-{mode}-{i}.json' if i in MISSING else old/f'replicate459-{i}.json'
        d=json.loads(path.read_text());p=d['panels'];t=d['train']
        if (d['main_sha']!=MAIN_SHA or d['reference']!=NEURAL195_SHA or d['rule_sha']!=FROZEN_HASH or
            [len(set(v)) for v in p]!=[40,12] or len(set(t))!=96 or set(p[0])&set(p[1]) or
            set(sum(p,[]))&set(t) or (i and (p!=panel or t!=train)) or len(d['rows'])!=1 or
            d['rows'][0]['schedule']!=list(task) or d['rows'][0]['seed']!=task[4] or mode not in d['rows'][0]):
            raise ValueError('Provenance')
        panel,train=p,t;rows.extend(d['rows'])
    result=dict(mode=mode,**evaluate(rows,mode),archive_run=ARCHIVE_RUN,
                reused_cases=6,recovered_cases=list(MISSING),rows=rows,promoted=False,
                limitations=['Unchanged seeds, modes, rollout counts and original 459 gates.',
                    'Six archived results plus two separately timed recoveries; progress logging in recovered runs.',
                    'No production or strategic quality promotion.'])
    Path(f'metrics464-{mode}.json').write_text(json.dumps(result,allow_nan=False))
    print('RESULT464',json.dumps({k:v for k,v in result.items() if k!='rows'},allow_nan=False))
    return result
if __name__=='__main__':report(sys.argv[1])
