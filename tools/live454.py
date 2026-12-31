"""Diagnostic only: checkpoint reuse in unchanged live hybrid search.

Every physical branch keeps the same world, target, action, policy and
training backup. Verify branch outcomes and visited paths, entire root
trees, live hooks and final state against a fresh full-replay trajectory.
"""
from collections import Counter
from contextlib import ExitStack
from copy import deepcopy
from hashlib import sha256
import json
from time import perf_counter
from unittest.mock import patch

from tools import rolling399,rolling404
from tools.checkpoint449 import initial
from tools.hybrid434 import Hybrid
from tools.ismcts355 import TreeController,run_game,horizon
from tools.pairedismcts374 import CompactController
from tools.rolling399 import Carry
from tools.oracle295 import observed_battle
from tools.teacher350 import search_probe,terminal

INDICES=(0,2,3,7)

class AuditedHybrid(Hybrid):
    def __init__(self,args):
        super().__init__(args);self.trees=[]
    def evaluate(self,rec):
        choice=super().evaluate(rec)
        self.trees.append(deepcopy(vars(self.delegate.tree)))
        return choice

def resume(args,ctl,start,outer_prefix):
    if ctl.pos or ctl.ordinal or ctl.root_turn is not None or not ctl.script:
        raise ValueError('Fresh branch required')
    target=ctl.script[-1]['event'];ordinal=start['ordinal']
    if target['turn']!=start['turn'] or target['ordinal']<=ordinal:
        raise ValueError('Wrong checkpoint boundary')
    skipped=[r for r in ctl.script if r['event']['ordinal']<=ordinal]
    if skipped!=start['prefix'] or ctl.script[:-1]!=outer_prefix:
        raise ValueError('Checkpoint prefix mismatch')
    ctl.script=[r for r in ctl.script if r['event']['ordinal']>ordinal];ctl.ordinal=ordinal
    b,agents=deepcopy(start['graph'])
    b.__class__=observed_battle(args[7],ctl)
    agents[ctl.seat].__class__=search_probe(args[0],ctl,args[4])
    if args[-1](b)!=start['state'] or b.turn!=start['turn'] or b.current!=ctl.seat:
        raise ValueError('Checkpoint state mismatch')
    own=reply=None
    while not b.finished:
        current=b.current;agents[current].play_turn(b)
        if ctl.root_turn is not None:
            if own is None and current==ctl.seat:own=horizon(b,ctl.seat)
            elif own is not None and current!=ctl.seat and reply is None:reply=horizon(b,ctl.seat)
    ctl.finish()
    if own is None:raise ValueError('Missing target measurement')
    return dict(terminal(b,ctl.seat),own=own,reply=reply if reply is not None else own)

def execution(args,restored):
    outer=AuditedHybrid(args);b,agents=initial(args,outer)
    start=None;counts=Counter();digest=sha256();capture=0.;captures=0
    def branch(a,ctl):
        if a is not args or not isinstance(ctl,TreeController) or not ctl.script:
            raise ValueError('Unexpected nested rollout')
        if ctl.rng_seed!=args[5] or ctl.seat!=outer.seat:
            raise ValueError('Branch identity mismatch')
        target=ctl.script[-1]['event'];choice=ctl.script[-1]['choice'];length=len(ctl.script)
        label=('carry' if isinstance(ctl,Carry) else 'frozen' if isinstance(ctl,CompactController) and ctl.frozen
               else 'training' if isinstance(ctl,CompactController) else 'ordinary')
        counts[label]+=1
        counts['same_turn_prefix']+=int(any(r['event']['turn']==target['turn'] for r in ctl.script[:-1]))
        counts['later_turn']+=int(target['turn']>4)
        if restored:
            if start is None:raise ValueError('No checkpoint')
            result=resume(a,ctl,start,outer.prefix)
        else:result=run_game(a,ctl)
        counts['hits']+=ctl.hits;counts['suffix_changes']+=ctl.suffix_changes
        trace=(label,target['ordinal'],target['turn'],choice,length,ctl.target_world,ctl.root_index,
               result,ctl.visited,ctl.root_turn,ctl.expanded,ctl.hits,ctl.suffix_changes,ctl.ordinal)
        digest.update(json.dumps(trace,sort_keys=True,allow_nan=False).encode());digest.update(b'\n')
        return result
    t=perf_counter()
    with ExitStack() as stack:
        # These are the two frozen modules that invoke every nested hybrid
        # rollout; no production API or global engine source is changed.
        for module in (rolling399,rolling404):stack.enter_context(patch.object(module,'run_game',branch))
        while not b.finished:
            current=b.current
            if restored and current==outer.seat:
                if any(not e['done'] for e in outer.active.values()):raise ValueError('Pending action')
                s=perf_counter()
                start=dict(graph=deepcopy((b,agents)),ordinal=outer.ordinal,state=args[-1](b),
                           turn=b.turn,prefix=list(outer.prefix))
                capture+=perf_counter()-s;captures+=1
            agents[current].play_turn(b)
    outer.finish()
    result=terminal(b,outer.seat);state=args[-1](b)
    n=sum(counts[k] for k in ('ordinary','training','frozen','carry'))
    expected=outer.rollouts+outer.control_rollouts+outer.extra_rollouts-1
    if n!=expected:raise ValueError('Physical branch accounting')
    trace=dict(result=result,anchors=outer.anchors,hooks=outer.hooks,counts=dict(counts),
               branch_digest=digest.hexdigest(),prefix=outer.prefix,trees=outer.trees,
               rollouts=n,final_state=state)
    return trace,perf_counter()-t,capture,captures

def compare(args):
    # Fixed deterministic order by seed, not timings.
    order=(False,True) if args[5]%2==0 else (True,False)
    values={};seconds={};captures={}
    for restored in order:
        values[restored],seconds[restored],elapsed,n=execution(args,restored);captures[restored]=(elapsed,n)
    if values[False]!=values[True]:
        keys=[k for k in values[False] if values[False][k]!=values[True][k]]
        raise ValueError('Live parity mismatch: '+','.join(keys))
    v=values[False]
    return dict(seed=args[5],exact=True,roots=len(v['anchors']),rollouts=v['rollouts'],counts=v['counts'],
        digest=v['branch_digest'],result=v['result'],full_seconds=seconds[False],restored_seconds=seconds[True],
        capture_seconds=captures[True][0],captured_turns=captures[True][1],
        later_roots=sum(a['turn']>4 for a in v['anchors']),same_turn_roots=sum(a['same_turn'] for a in v['anchors']),
        switches=sum(a['live_method']=='ordinary' for a in v['anchors']))
