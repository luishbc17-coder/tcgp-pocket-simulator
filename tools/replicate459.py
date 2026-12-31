"""Fresh paired performance replication, plus the released four-root mode.

No new policy, engine or model parameters. The same fresh inputs are used
for full and checkpoint replays in each mode. The public four-root adapter
is checked independently against the instrumented baseline.
"""
from copy import deepcopy
from random import Random
from statistics import mean
from unittest.mock import patch

from ismcts_rolling_trial import run_rolling_trial
from tools import live454
from tools.expanded414 import ObservedFour
from tools.teacher350 import SCORE

START=777_000_000
N=8

def schedule():
    rng=Random(45901)
    rows=[]
    for panel,size in ((0,40),(1,12)):
        indices=rng.sample(range(size),8)
        for opponent in (0,1):
            for j in (0,1):
                k=4*opponent+2*j
                offset=(panel^opponent^j)+2*j
                rows.append((panel,opponent,indices[k],indices[k+1],START+len(rows),offset))
    return rows

class AuditedFour(ObservedFour):
    def __init__(self,args):
        super().__init__(args)
        self.control_rollouts=self.extra_rollouts=0
        self.trees=[]
    def evaluate(self,rec):
        choice=super().evaluate(rec)
        self.trees.append(deepcopy(vars(self.delegate.tree)))
        return choice

def four(args):
    values={};seconds={};captures={}
    order=(False,True) if args[5]%2==0 else (True,False)
    with patch.object(live454,'AuditedHybrid',AuditedFour):
        for restored in order:
            values[restored],seconds[restored],elapsed,n=live454.execution(args,restored)
            captures[restored]=(elapsed,n)
    if values[False]!=values[True]:
        raise ValueError('Four-root parity mismatch: '+','.join(k for k in values[False] if values[False][k]!=values[True][k]))
    v=values[False];published=run_rolling_trial(args)
    expected=[dict({k:z for k,z in a.items() if k!='confirmation'},
                   plan_means=[mean(SCORE[x] for x in r) for r in a['plan_selection']]) for a in v['anchors']]
    if (published['result']!=v['result'] or published['decisions']!=expected or published['simulations']!=1+v['rollouts']
        or published['policy']!='rolling399' or not published['experimental']):
        raise ValueError('Published adapter parity')
    return dict(seed=args[5],exact=True,roots=len(v['anchors']),rollouts=v['rollouts'],counts=v['counts'],
        digest=v['branch_digest'],result=v['result'],full_seconds=seconds[False],restored_seconds=seconds[True],
        capture_seconds=captures[True][0],captured_turns=captures[True][1],
        later_roots=sum(a['turn']>4 for a in v['anchors']),published_adapter_exact=True)

def compare(args):
    if args[5]%2==0:
        a=live454.compare(args);b=four(args)
    else:
        b=four(args);a=live454.compare(args)
    return dict(seed=args[5],hybrid=a,four=b)
