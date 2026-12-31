"""Isolated per-match checkpoint backend for the already released four-root policy.

No global monkeypatch, production routing, model or engine changes. The
frozen Rolling.evaluate body differs only in its private replay call.
"""
from copy import deepcopy
from statistics import mean
from time import perf_counter
import json
from tools.rolling399 import Rolling,CAP,CONFIRM,Carry
from tools.ismcts355 import TreeController,InfoTree,ROOT,horizon
from tools.pairedismcts374 import CompactController
from tools.guarded379 import TRAIN,SELECT,guard
from tools.teacher350 import SCORE,DISCOVERY,choose_best,search_probe,terminal
from tools.oracle295 import observed_battle
from ismcts_trial import ROLLOUTS_PER_ACTION

def initial(args,ctl):
    prior,rival,decks,zones,lines,seed,offset,battle,snapshot=args
    side=(offset//2)%2;first=side if offset%2==0 else 1-side
    ds=decks[::-1] if side else decks;zs=zones[::-1] if side else zones
    agents=[rival(lines),rival(lines)];agents[side]=search_probe(prior,ctl,lines)(lines)
    for a,d in zip(agents,ds):
        if hasattr(a,'configure_own_deck'):a.configure_own_deck(d)
    opens=tuple(getattr(a,'select_opening',None) for a in agents)
    kwargs=dict(opening_selectors=opens) if any(opens) else {}
    b=observed_battle(battle,ctl)(*ds,*zs,seed=seed,force_first=first,collect_trace=False,**kwargs)
    return b,agents

def resume(args,ctl,start,outer_prefix,*, copier=deepcopy):
    if ctl.pos or ctl.ordinal or ctl.root_turn is not None or not ctl.script:
        raise ValueError('Fresh branch required')
    target=ctl.script[-1]['event'];ordinal=start['ordinal']
    if target['turn']!=start['turn'] or target['ordinal']<=ordinal:
        raise ValueError('Wrong checkpoint boundary')
    skipped=[r for r in ctl.script if r['event']['ordinal']<=ordinal]
    if skipped!=start['prefix'] or ctl.script[:-1]!=outer_prefix:
        raise ValueError('Checkpoint prefix mismatch')
    ctl.script=[r for r in ctl.script if r['event']['ordinal']>ordinal];ctl.ordinal=ordinal
    b,agents=copier(start['graph'])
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

class CheckpointRolling(Rolling):
    def __init__(self,args,cap,audit,*,copier=deepcopy,branch_observer=None):
        super().__init__(args,cap,audit)
        self.turn_start=None
        self.copier=copier
        self.branch_observer=branch_observer
    def replay(self,args,ctl):
        if args is not self.args or ctl.seat!=self.seat or ctl.rng_seed!=self.rng_seed or not isinstance(ctl,TreeController):
            raise ValueError('Branch identity mismatch')
        if self.turn_start is None:raise ValueError('Missing turn checkpoint')
        out=resume(args,ctl,self.turn_start,self.prefix,copier=self.copier)
        if self.branch_observer is not None:self.branch_observer(out,ctl.visited)
        return out
    def evaluate(self,rec):
        prior=self.delegate
        ev=rec["event"];legal=ev["legal"];n=len(legal);ref=legal.index(ev["selected"])
        tree=InfoTree(n);prefix=list(self.prefix)
        def branch(i,w,planned=False,frozen=False):
            cls=CompactController if planned else TreeController
            ctl=cls(self.rng_seed,self.seat,self.snapshot,[*prefix,dict(rec,choice=legal[i])],
                    w,tree if planned else None,i,frozen)
            out=self.replay(self.args,ctl);self.rollouts+=1
            return out,ctl
        vals=[[branch(i,w)[0] for w in range(DISCOVERY)] for i in range(n)]
        flat=choose_best(vals,ref)
        for w in range(TRAIN):
            for j in range(n):
                i=(j+w)%n;out,ctl=branch(i,2000+w,True)
                tree.backup(ctl.visited,SCORE[out["outcome"]])
        frozen=json.dumps(tree.nodes,sort_keys=True)
        selection=[[branch(i,5000+w,True,True)[0]["outcome"] for w in range(SELECT)] for i in range(n)]
        root,bounds=guard(selection,flat)
        old_frozen=json.dumps(prior.tree.nodes,sort_keys=True) if prior is not None else None
        confirm=[]
        if self.audit:
            for w in range(CONFIRM):
                wid=10000+w
                plain,_=branch(flat,wid)
                planned,_=branch(root,wid,True,True)
                if prior is None:
                    carry=branch(ref,wid)[0]
                else:
                    ctl=Carry(self.rng_seed,self.seat,self.snapshot,prefix,rec,wid,prior)
                    carry=self.replay(self.args,ctl);self.rollouts+=1
                confirm.append(dict(flat=plain,plan=planned,carry=carry))
        if frozen!=json.dumps(tree.nodes,sort_keys=True):raise ValueError("Decision tree changed after selection")
        if prior is not None and old_frozen!=json.dumps(prior.tree.nodes,sort_keys=True):raise ValueError("Carry tree changed")
        report=dict(kind=ev["kind"],turn=ev["turn"],ordinal=ev["ordinal"],legal=legal,base=ref,flat=flat,root=root,
            prefix_records=len(prefix),flat_means=[mean(SCORE[x["outcome"]] for x in v) for v in vals],
            plan_selection=selection,bounds=bounds,root_visits=tree.nodes[ROOT],nodes=len(tree.nodes),confirmation=confirm,
            suffix_changes=0,suffix_nodes=0,simulations=n*ROLLOUTS_PER_ACTION+(3*CONFIRM if self.audit else 0))
        self.delegate=CompactController(self.rng_seed,self.seat,self.snapshot,[],None,tree,root,True)
        self.delegate.root_turn=ev["turn"];self.delegate.visited=[(ROOT,root)]
        self.delegate.active=self.active
        self.anchors.append(report)
        return legal[root]


def run_checkpoint_rolling(args,cap=CAP,audit=False,*,copier=deepcopy,branch_observer=None):
    if type(cap) is not int or not 1<=cap<=CAP:raise ValueError('Root cap')
    start=perf_counter();ctl=CheckpointRolling(args,cap,audit,copier=copier,branch_observer=branch_observer)
    b,agents=initial(args,ctl)
    while not b.finished:
        current=b.current
        if current==ctl.seat and len(ctl.anchors)<cap:
            if any(not e['done'] for e in ctl.active.values()):raise ValueError('Pending action')
            ctl.turn_start=dict(graph=copier((b,agents)),ordinal=ctl.ordinal,state=args[-1](b),
                                turn=b.turn,prefix=list(ctl.prefix))
        agents[current].play_turn(b)
        ctl.turn_start=None
    ctl.finish();result=terminal(b,ctl.seat)
    if ctl.rollouts!=1+sum(a['simulations'] for a in ctl.anchors):raise ValueError('Rollout accounting')
    return dict(result=result,anchors=ctl.anchors,simulations=ctl.rollouts,seconds=perf_counter()-start)
