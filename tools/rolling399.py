"""Bounded receding-horizon experiment over existing audited decision hooks.

At most one newly trained root per own turn. Prior actual choices are replayed
exactly before each sampled hidden world. No new rules or policy weights.
"""
from statistics import mean
from time import perf_counter
import json
from tools.teacher350 import SearchController,KINDS,SCORE,DISCOVERY,MAX_OPTIONS,choose_best,safe,world_state
from tools.ismcts355 import TreeController,InfoTree,ROOT,run_game
from tools.pairedismcts374 import CompactController
from tools.guarded379 import TRAIN,SELECT,guard
from ismcts_trial import ROLLOUTS_PER_ACTION,run_trial

CAP=4
CONFIRM=64

def event(b,kind,action,opts,selected,subtype,ordinal):
    return dict(kind=kind,action=action,turn=b.turn,ordinal=ordinal,
                selected=selected,legal=list(opts),subtype=subtype)

class Carry(CompactController):
    """Evaluate continuing the previous frozen plan at a new root checkpoint."""
    def __init__(self,seed,side,snapshot,prefix,rec,w,prior):
        super().__init__(seed,side,snapshot,[*prefix,dict(rec,choice=rec["event"]["selected"])],
            w,prior.tree,prior.root_index,True)
        self.old_turn=prior.root_turn
        self.old_visited=list(prior.visited)
        self.old_expanded=prior.expanded
        self.target=rec
    def choose(self,b,kind,action,opts,selected,subtype):
        if self.root_turn is None and self.ordinal+1==self.target["event"]["ordinal"]:
            if (self.pos!=len(self.script)-1 or
                event(b,kind,action,opts,selected,subtype,self.ordinal+1)!=self.target["event"]
                or self.snapshot(b)!=self.target["state"]):
                raise ValueError("Carry checkpoint mismatch")
            self.pos+=1
            world_state(b,self.rng_seed,self.ordinal+1,self.target_world)
            self.root_turn=self.old_turn;self.visited=list(self.old_visited);self.expanded=self.old_expanded
        return super().choose(b,kind,action,opts,selected,subtype)

class Rolling(SearchController):
    def __init__(self,args,cap,audit):
        seed=args[5];seat=(args[6]//2)%2
        super().__init__(seed,seat,args[-1])
        self.args=args;self.rng_seed=seed;self.cap=cap;self.audit=audit
        self.first_kind=KINDS[seed%len(KINDS)]
        self.delegate=None;self.prefix=[];self.anchors=[];self.rollouts=1
    def evaluate(self,rec):
        prior=self.delegate
        ev=rec["event"];legal=ev["legal"];n=len(legal);ref=legal.index(ev["selected"])
        tree=InfoTree(n);prefix=list(self.prefix)
        def branch(i,w,planned=False,frozen=False):
            cls=CompactController if planned else TreeController
            ctl=cls(self.rng_seed,self.seat,self.snapshot,[*prefix,dict(rec,choice=legal[i])],
                    w,tree if planned else None,i,frozen)
            out=run_game(self.args,ctl);self.rollouts+=1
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
                    carry=run_game(self.args,ctl);self.rollouts+=1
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
    def choose(self,b,kind,action,opts,selected,subtype):
        eligible=(selected in opts and 2<=len(opts)<=MAX_OPTIONS and kind in KINDS and safe(b))
        first=not self.anchors
        root_now=eligible and len(self.anchors)<self.cap and (
            (first and (kind==self.first_kind or b.turn>=8)) or
            (not first and b.turn>self.anchors[-1]["turn"]))
        if root_now:
            if b.current!=self.seat or b.finished or not b._in_turn:raise ValueError("Invalid new decision")
            self.ordinal+=1
            rec=dict(event=event(b,kind,action,opts,selected,subtype,self.ordinal),state=self.snapshot(b))
            choice=self.evaluate(rec)
            self.prefix.append(dict(rec,choice=choice))
            if kind!="support":self.expect(kind,action,b.turn,opts[choice])
            return choice
        if self.delegate is None:
            self.ordinal+=1;return selected
        # Existing frozen suffix policy is executed unchanged until a new root
        # is eligible. Save explicitly visited actions for exact replay later.
        d=self.delegate;d.ordinal=self.ordinal;before=len(d.visited);changes=d.suffix_changes
        rec=dict(event=event(b,kind,action,opts,selected,subtype,self.ordinal+1),state=self.snapshot(b)) if eligible else None
        choice=d.choose(b,kind,action,opts,selected,subtype);self.ordinal=d.ordinal
        if len(d.visited)>before:
            if rec is None:raise ValueError("Missing suffix checkpoint")
            self.prefix.append(dict(rec,choice=choice))
            self.anchors[-1]["suffix_nodes"]+=1
            self.anchors[-1]["suffix_changes"]+=d.suffix_changes-changes
        return choice

def run_rolling(args,cap=CAP,audit=True):
    if type(cap) is not int or not 1<=cap<=CAP:raise ValueError("Root cap")
    start=perf_counter();ctl=Rolling(args,cap,audit)
    result=run_game(args,ctl)
    if ctl.rollouts!=1+sum(a["simulations"] for a in ctl.anchors):raise ValueError("Rollout accounting")
    return dict(result=result,anchors=ctl.anchors,simulations=ctl.rollouts,seconds=perf_counter()-start)

def terminal_only(r):
    return {k:r[k] for k in ("outcome","points","energy","turn")}

def compare(args):
    single=run_trial(args);rolling=run_rolling(args)
    d=single["decision"];a=rolling["anchors"]
    if (d is None)!= (not a):raise ValueError("First anchor coverage differs")
    if d is not None:
        r=a[0]
        if (r["kind"],r["turn"],r["ordinal"],r["legal"],r["base"],r["flat"],r["root"],
            r["flat_means"],r["plan_selection"],r["bounds"],r["root_visits"],r["nodes"])!=(
            d["kind"],d["turn"],d["ordinal"],d["legal"],d["base"],d["flat"],d["root"],
            d["flat_means"],d["selection"],d["bounds"],d["root_visits"],d["nodes"]):raise ValueError("First root parity")
    if len(a)<2 and rolling["result"]!=terminal_only(single["result"]):raise ValueError("Single-root result parity")
    return dict(seed=args[5],single=terminal_only(single["result"]),single_simulations=single["simulations"],
        rolling=rolling["result"],anchors=a,simulations=rolling["simulations"],seconds=rolling["seconds"])
