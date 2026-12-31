"""Experimental, Linux-only forked replay batches for independent worlds.

Frozen tree, same observation, same supplied world IDs, same ordered results.
Never route this module into the production application; the dependent tree
training is intentionally unchanged in the parent. Fork rather than serialize
runtime-generated checkpoint classes. Each pool is scoped to one frozen phase,
no persistent worker state across game roots or independent matches.
"""
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from copy import deepcopy
import json
from statistics import mean
from time import perf_counter
from tools.checkpoint469 import CheckpointRolling,initial
from tools.rolling399 import CAP,CONFIRM,Carry
from tools.ismcts355 import TreeController,InfoTree,ROOT
from tools.pairedismcts374 import CompactController
from tools.guarded379 import TRAIN,SELECT,guard
from tools.teacher350 import SCORE,DISCOVERY,choose_best,terminal
from ismcts_trial import ROLLOUTS_PER_ACTION

# This global is set ONLY by the initializer in an isolated child process.
_worker_context=None

def initialize_worker(owner,rec,tree,prefix,planned):
    global _worker_context
    _worker_context=(owner,rec,tree,prefix,planned)

def evaluate_world(task):
    if _worker_context is None:raise ValueError('Missing worker context')
    i,w=task;owner,rec,tree,prefix,planned=_worker_context
    cls=CompactController if planned else TreeController
    legal=rec['event']['legal']
    ctl=cls(owner.rng_seed,owner.seat,owner.snapshot,[*prefix,dict(rec,choice=legal[i])],
            w,tree if planned else None,i,planned)
    # A frozen tree must never be updated, including in an isolated process.
    before=json.dumps(tree.nodes,sort_keys=True) if planned else None
    out=owner.replay(owner.args,ctl)
    if planned and before!=json.dumps(tree.nodes,sort_keys=True):raise ValueError('Frozen worker tree changed')
    return i,w,out['outcome'] if planned else out

class ParallelCheckpointRolling(CheckpointRolling):
    def __init__(self,args,cap,audit,workers):
        super().__init__(args,cap,audit)
        self.workers=workers; self.phases=[]
    def independent(self,rec,tree,prefix,n,planned):
        count=SELECT if planned else DISCOVERY
        start=5000 if planned else 0
        tasks=[(i,start+w) for i in range(n) for w in range(count)]
        before=perf_counter()
        # Fresh pool after training; a child cannot observe a partially built tree.
        with ProcessPoolExecutor(max_workers=self.workers,mp_context=get_context('fork'),
                initializer=initialize_worker,initargs=(self,rec,tree,prefix,planned)) as pool:
            rows=list(pool.map(evaluate_world,tasks,chunksize=4))
        if [(i,w) for i,w,_ in rows]!=tasks:raise ValueError('Missing or reordered world')
        self.rollouts+=len(tasks)
        self.phases.append(dict(turn=rec['event']['turn'],ordinal=rec['event']['ordinal'],
            phase='selection' if planned else 'discovery',rollouts=len(tasks),seconds=perf_counter()-before))
        return [[rows[i*count+w][2] for w in range(count)] for i in range(n)]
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
        vals=self.independent(rec,tree,prefix,n,False)
        flat=choose_best(vals,ref)
        for w in range(TRAIN):
            for j in range(n):
                i=(j+w)%n;out,ctl=branch(i,2000+w,True)
                tree.backup(ctl.visited,SCORE[out["outcome"]])
        frozen=json.dumps(tree.nodes,sort_keys=True)
        selection=self.independent(rec,tree,prefix,n,True)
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


def run_parallel_rolling(args,workers,cap=CAP,audit=False):
    if type(cap) is not int or not 1<=cap<=CAP:raise ValueError('Root cap')
    if audit:raise ValueError("Experimental path supports opt-in no-confirmation policy only")
    if workers not in (2,4):raise ValueError("Worker count")
    start=perf_counter();ctl=ParallelCheckpointRolling(args,cap,audit,workers)
    b,agents=initial(args,ctl)
    while not b.finished:
        current=b.current
        if current==ctl.seat and len(ctl.anchors)<cap:
            if any(not e['done'] for e in ctl.active.values()):raise ValueError('Pending action')
            ctl.turn_start=dict(graph=deepcopy((b,agents)),ordinal=ctl.ordinal,state=args[-1](b),
                                turn=b.turn,prefix=list(ctl.prefix))
        agents[current].play_turn(b)
        ctl.turn_start=None
    ctl.finish();result=terminal(b,ctl.seat)
    if ctl.rollouts!=1+sum(a['simulations'] for a in ctl.anchors):raise ValueError('Rollout accounting')
    return dict(result=result,anchors=ctl.anchors,simulations=ctl.rollouts,seconds=perf_counter()-start),ctl.phases
