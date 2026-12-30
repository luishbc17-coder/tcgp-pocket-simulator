"""Opt-in execution adapter for the validated, bounded information-set search.

Reuses audited policy hooks; deliberately does not alter default agent modes.
Only selection/training worlds run during normal use; no evaluation labels.
"""
from statistics import mean
from time import perf_counter
import json
from tools.teacher350 import SearchController,KINDS,SCORE,DISCOVERY,MAX_OPTIONS,choose_best
from tools.ismcts355 import TreeController,InfoTree,ROOT,run_game
from tools.guarded379 import TRAIN,SELECT,guard
from tools.pairedismcts374 import CompactController

ROLLOUTS_PER_ACTION=DISCOVERY+TRAIN+SELECT
MAX_ROLLOUTS=MAX_OPTIONS*ROLLOUTS_PER_ACTION+2

class ReportingCompact(CompactController):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.decisions=[]
    def choose(self,b,kind,action,opts,selected,subtype):
        existing=self.root_turn is not None
        before=len(self.visited)
        choice=super().choose(b,kind,action,opts,selected,subtype)
        if existing and len(self.visited)>before:
            key,_=self.visited[-1]
            if key==ROOT:raise ValueError("Unexpected repeated root")
            node=self.tree.nodes[key]
            self.decisions.append(dict(kind=kind,turn=b.turn,selected=str(choice),reference=str(selected),
                changed=choice!=selected,options=[dict(option=str(k),visits=n,
                    estimate=v/n if n else None) for k,(n,v) in zip(opts,node)]))
        return choice

def run_trial(args):
    start=perf_counter();seed=args[5];seat=(args[6]//2)%2;snapshot=args[-1];anchor=[]
    def capture(prefix,record):
        if prefix or anchor:raise ValueError("Multiple root anchors")
        anchor.append(record);scout.pick=None
        return record["event"]["selected"],{}
    scout=SearchController(seed,seat,snapshot,pick=capture,first_kind=KINDS[seed%len(KINDS)])
    scout.rng_seed=seed
    baseline=run_game(args,scout)
    if not anchor:
        return dict(seed=seed,baseline=baseline,result=baseline,decision=None,suffix=[],simulations=1,
                    elapsed_seconds=perf_counter()-start,policy="guarded379",experimental=True)
    rec=anchor[0];ev=rec["event"];legal=ev["legal"];n=len(legal);ref=legal.index(ev["selected"])
    if not 2<=n<=MAX_OPTIONS:raise ValueError("Decision cap")
    tree=InfoTree(n);simulations=1
    def branch(i,w,planned=False,frozen=False,reporting=False):
        nonlocal simulations
        cls=ReportingCompact if reporting else CompactController if planned else TreeController
        ctl=cls(seed,seat,snapshot,[dict(rec,choice=legal[i])],w,tree if planned else None,i,frozen)
        out=run_game(args,ctl);simulations+=1
        if simulations>MAX_ROLLOUTS:raise ValueError("Rollout budget exceeded")
        return out,ctl
    flat_train=[[branch(i,w)[0] for w in range(DISCOVERY)] for i in range(n)]
    f=choose_best(flat_train,ref)
    for w in range(TRAIN):
        for j in range(n):
            i=(j+w)%n;out,ctl=branch(i,2000+w,True)
            tree.backup(ctl.visited,SCORE[out["outcome"]])
    frozen=json.dumps(tree.nodes,sort_keys=True)
    selection=[[branch(i,5000+w,True,True)[0]["outcome"] for w in range(SELECT)] for i in range(n)]
    g,bounds=guard(selection,f)
    if frozen!=json.dumps(tree.nodes,sort_keys=True):raise ValueError("Selection changed tree")
    out,ctl=branch(g,None,True,True,True)
    if frozen!=json.dumps(tree.nodes,sort_keys=True):raise ValueError("Actual execution changed tree")
    if simulations!=2+n*ROLLOUTS_PER_ACTION:raise ValueError("Rollout accounting")
    report=dict(kind=ev["kind"],turn=ev["turn"],ordinal=ev["ordinal"],legal=legal,base=ref,flat=f,root=g,
        flat_means=[mean(SCORE[x["outcome"]] for x in v) for v in flat_train],selection=selection,
        plan_means=[mean(SCORE[x] for x in v) for v in selection],bounds=bounds,
        actual_suffix_changes=ctl.suffix_changes,root_visits=tree.nodes[ROOT],nodes=len(tree.nodes))
    return dict(seed=seed,baseline=baseline,result=out,decision=report,suffix=ctl.decisions,simulations=simulations,
        elapsed_seconds=perf_counter()-start,policy="guarded379",experimental=True)

def trial_match(left,right,energy_left,energy_right,lines,*,seed,opponent="strategic",offset=0):
    """Public optional adapter. The validated pilot assumes known rosters."""
    from battle_audit import AuditedBattle
    from batch_runner import MODE_AGENTS
    from pilot_ablation import _state
    from neural195 import Neural195Direct,parameters
    if opponent not in ("strategic","planning"):raise ValueError("Opponent not validated")
    if type(seed) is not int or not 0<=seed<=2_000_000_000 or type(offset) is not int or not 0<=offset<=3:
        raise ValueError("Invalid seed or starting position")
    parameters()
    return run_trial((Neural195Direct,MODE_AGENTS[opponent],(left,right),
        (tuple(energy_left),tuple(energy_right)),lines,seed,offset,AuditedBattle,_state))

def assert_parity(trial,offline):
    """Check the executable candidate against the frozen benchmark run."""
    from tools.analysis379 import validate
    validate(offline)
    d=trial["decision"];a=offline["anchor"]
    if trial["baseline"]!=offline["baseline"] or trial["result"]!=offline["guarded"] or trial["seed"]!=offline["seed"]:
        raise ValueError("Terminal parity")
    if (d is None)!=(a is None):raise ValueError("Anchor parity")
    if d is None:
        if trial["simulations"]!=1 or trial["suffix"]:raise ValueError("No-anchor trial")
        return
    if (d["kind"],d["turn"],d["legal"],d["base"],d["flat"],d["root"])!=(a["kind"],a["turn"],a["legal"],a["base"],a["roots"]["flat"],a["roots"]["guarded"]):
        raise ValueError("Decision parity")
    if (d["flat_means"]!=a["flat_means"] or d["selection"]!=a["selection"]["plan"] or
        d["bounds"]!=a["plan_bounds"] or d["root_visits"]!=a["root_visits"] or d["nodes"]!=a["nodes"] or
        d["actual_suffix_changes"]!=a["actual_changes"]["guarded"] or
        sum(x["changed"] for x in trial["suffix"])!=d["actual_suffix_changes"]):
        raise ValueError("Search or suffix parity")
    if trial["simulations"]!=2+len(d["legal"])*ROLLOUTS_PER_ACTION:raise ValueError("Trial budget")
