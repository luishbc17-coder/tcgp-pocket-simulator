"""Cycle 6. Paired public-information lookahead at ordinary retreat decisions."""
import argparse
from benchmark_integrity import verify_manifest, paired_summary
import gzip
import hashlib
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from action_learning import index_of, legal
import decision_events as events
from development_model import IntegratedPilot
from evolution_statistics import paired_interval
from monte_carlo import _decode, _hypotheses, _seed, sampled_battle, continuation
from position_value import FEATURES
import regression_experiment as common
from training_agent import Profile

BASE = 3400000000
ROUNDS = 8
SAMPLES = 3
MARGIN = .10

def choose(values, prior):
    base = values[prior]
    eligible = []
    for k, vs in values.items():
        if k == prior:
            continue
        diff = [v-r for v,r in zip(vs,base,strict=True)]
        gain = sum(diff)/SAMPLES
        if (len(diff)==SAMPLES and gain>=MARGIN and
                sum(d>.02 for d in diff)>=2 and min(diff)>-.08):
            eligible.append((gain,-k))
    return -max(eligible)[1] if eligible else prior

def init(memory,catalog,artifact,value):
    global pool,weights
    events.init(memory,catalog,artifact)
    cfg=common.read(value)['belief']
    pool=_decode(json.dumps(dict(cards=cfg['cards'],pool=cfg['pool'])))
    weights=cfg['weights']
    if not pool or len(weights)!=len(FEATURES):
        raise ValueError('Incompatible position model')

class Reference(IntegratedPilot):
    def __init__(self,line):
        b=common.base
        super().__init__(line,Profile(**b['profile']),b['model'],b['opening'],b.get('development'))

def resolve_target(player, board, chosen):
    current = player.all_in_play()
    if (type(chosen) is not int or not 0 <= chosen < len(board)
            or len(current) != len(board)
            or any(a is not b for a, b in zip(board, current))):
        raise ValueError('Invalid or stale retreat slot')
    if chosen == 0:
        return None
    if board[chosen] is not player.bench[chosen-1]:
        raise ValueError('Retreat target mismatch')
    return board[chosen]


def preflight(root, inputs):
    spec = json.loads((root/'manifest_ciclo62.json').read_text())
    verify_manifest(root, spec['sources'])
    for role, path in zip(('memory','catalog','artifact','value'), inputs, strict=True):
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != spec['inputs'][role]:
            raise ValueError('Frozen benchmark input mismatch: ' + role)
    return spec


class Search(Reference):
    def __init__(self, line, log=None):
        super().__init__(line)
        self.log_search = [] if log is None else log


    def _coordinate_action(self,b,kind,proposed):
        prior=super()._coordinate_action(b,kind,proposed)
        if kind!='retreat' or self.log_search or b.finished:
            return prior
        side=b.current
        p,foe=b.players[side],b.players[1-side]
        if not p.active or not foe.active or not p.bench or not legal(b,p,kind,p.bench[0]):
            return prior
        if prior is None and not p.item_locked and any(c.effect=='x_speed' for c in p.playable_hand()):
            return prior
        old=0 if prior is None else index_of(p,prior)
        routes=self._routes(b,p,foe,cards=False)
        board=tuple(p.all_in_play())
        if [r['index'] for r in routes] != list(range(len(board))) or old is None:
            raise ValueError('Inconsistent retreat routes')
        current=next(r for r in routes if r['index']==old)
        if current['finish'] or (not old and not current['danger'] and not any(r['ko'] for r in routes[1:])):
            return prior
        context,belief=_hypotheses(b,side,pool)
        if not belief:
            return prior
        seed=_seed(b,side)^0x601
        values={r['index']:[] for r in routes}
        for n in range(SAMPLES):
            for k in values:
                sim=sampled_battle(b,side,context,belief,seed+n*104729)
                # Approximate current suffix, then opponent reply and own turn.
                v=continuation(sim,side,kind,k or None,self.line_map,weights,2)
                values[k].append(v)
        new=choose(values,old)
        self.log_search.append(dict(turn=b.turn,prior=old,chosen=new,values=values,
                                    hypotheses=len(belief),points=[p.points,foe.points],
                                    danger=current['danger'],ko=current['ko']))
        return resolve_target(p,board,new)

def evaluate(task):
    i,j,seed,r=task
    log=[]
    class Pilot(Search):
        def __init__(self,line):
            super().__init__(line,log)
    row=dict(deck=i,rival=j,seed=seed,offset=r,search=log)
    arms=[('reference',Reference),('candidate',Pilot)]
    if r in (1,2,4,7):
        arms.reverse()
    for label,cls in arms:
        start=time.process_time()
        row[label]=common.run(i,j,seed,r,1,cls)[0][0]
        row[label+'_cpu']=time.process_time()-start
    if len(log)>1:
        raise ValueError('Search budget exceeded')
    if not log or log[0]['prior']==log[0]['chosen']:
        if row['reference']!=row['candidate']:
            raise ValueError('Unexpected intervention')
    return row

def tasks():
    return [(i,j,BASE+10000*i+1000*j,r) for i in range(42)
            for j in range(5) if i!=j for r in range(ROUNDS)]

def summary(rows):
    up=sum(r['candidate']=='left' and r['reference']!='left' for r in rows)
    down=sum(r['candidate']!='left' and r['reference']=='left' for r in rows)
    logs=[s for r in rows for s in r['search']]
    n=len(rows)
    return dict(pairs=n,up=up,down=down,delta_pp=100*(up-down)/n,
                ci_pp=[100*x for x in paired_interval(up,down,n)],
                searches=len(logs),changed=sum(s['prior']!=s['chosen'] for s in logs),
                continuations=sum(len(s['values'])*SAMPLES for s in logs),
                arms={k:dict(wins=sum(r[k]=='left' for r in rows),
                             cpu=sum(r[k+'_cpu'] for r in rows)) for k in ('reference','candidate')})

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('memory','catalog','artifact','value','output'):
        parser.add_argument('--'+key,required=True)
    parser.add_argument('--workers',type=int,default=4)
    a=parser.parse_args()
    sources=(a.memory,a.catalog,a.artifact,a.value)
    root=Path(__file__).resolve().parent
    spec=preflight(root,sources)
    hashes={Path(p).name:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in (*sources,__file__)}
    with ProcessPoolExecutor(a.workers,initializer=init,initargs=sources) as pool_exec:
        rows=list(pool_exec.map(evaluate,tasks(),chunksize=4))
    if preflight(root,sources)!=spec:
        raise ValueError("Benchmark changed during execution")
    paired_summary(rows)
    report=dict(schema=2,manifest=spec,reference='a89c42491355416c',seed=BASE,rounds=ROUNDS,
                samples=SAMPLES,margin=MARGIN,sha256=hashes,summary=summary(rows),rows=rows)
    Path(a.output).write_bytes(gzip.compress(json.dumps(report,allow_nan=False).encode(),mtime=0))
    print(report['summary'])

if __name__=='__main__':
    main()
