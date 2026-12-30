"""Paired, independently checked choice of a root and fixed-root suffix control."""
from math import sqrt
from statistics import mean,stdev,NormalDist
import json
from tools.teacher350 import SearchController,KINDS,SCORE,DISCOVERY,choose_best
from tools.ismcts355 import TreeController,InfoTree,run_game
from tools.pairedismcts374 import CompactController

TRAIN=48
SELECT=96
VERIFY=96
MARGIN=.02
ALPHA=.05
ARMS=("large_flat","fixed","guarded")

def guard(rows,incumbent):
    """Select using only paired discovery outcomes; multiple candidate penalty.
    Approximate normal lower bound is a conservative screening heuristic,
    not an exact finite-sample guarantee. Ties favor the existing action.
    """
    n=len(rows);m=len(rows[incumbent])
    if m<2 or any(len(v)!=m for v in rows) or any(x not in SCORE for v in rows for x in v):
        raise ValueError("Incomplete paired selection")
    z=NormalDist().inv_cdf(1-ALPHA/max(1,n-1))
    bounds=[]
    for v in rows:
        dif=[SCORE[a]-SCORE[b] for a,b in zip(v,rows[incumbent])]
        bounds.append(mean(dif)-z*stdev(dif)/sqrt(m))
    best=max(range(n),key=lambda i:(bounds[i],i==incumbent,-i))
    return (best if bounds[best]>MARGIN else incumbent),bounds

def run(args):
    seed=args[5];side=(args[6]//2)%2;snapshot=args[-1];anchor=[]
    def capture(prefix,record):
        if anchor or prefix:raise ValueError("Multiple anchors")
        anchor.append(record);scout.pick=None
        return record["event"]["selected"],{}
    scout=SearchController(seed,side,snapshot,pick=capture,first_kind=KINDS[seed%len(KINDS)])
    scout.rng_seed=seed
    baseline=run_game(args,scout)
    if not anchor:return dict(seed=seed,baseline=baseline,flat=baseline,**{k:baseline for k in ARMS},anchor=None,simulations=1)
    rec=anchor[0];ev=rec["event"];legal=ev["legal"];n=len(legal);ref=legal.index(ev["selected"])
    simulations=1;tree=InfoTree(n)
    def branch(i,w,planned=False,frozen=False):
        nonlocal simulations
        cls=CompactController if planned else TreeController
        ctl=cls(seed,side,snapshot,[dict(rec,choice=legal[i])],w,tree if planned else None,i,frozen)
        out=run_game(args,ctl);simulations+=1
        return out,ctl
    flat_train=[[branch(i,w)[0] for w in range(DISCOVERY)] for i in range(n)]
    f=choose_best(flat_train,ref)
    for w in range(TRAIN):
        for j in range(n):
            i=(j+w)%n;r,ctl=branch(i,2000+w,True)
            tree.backup(ctl.visited,SCORE[r["outcome"]])
    frozen=json.dumps(tree.nodes,sort_keys=True)
    # Equal worlds for all actions and both continuation types.
    selection={k:[[branch(i,5000+w,p,True)[0]["outcome"] for w in range(SELECT)] for i in range(n)]
               for k,p in (("plain",False),("plan",True))}
    large,plain_bounds=guard(selection["plain"],f)
    g,plan_bounds=guard(selection["plan"],f)
    if frozen!=json.dumps(tree.nodes,sort_keys=True):raise ValueError("Selection changed tree")
    audit=[[branch(i,10000+w)[0] for w in range(VERIFY)] for i in range(n)]
    confirmed={}
    for i in sorted({f,g}):
        rows=[]
        for w in range(VERIFY):
            out,ctl=branch(i,10000+w,True,True)
            if not ctl.suffix_changes and out!=audit[i][w]:raise ValueError("Unchanged suffix divergence")
            rows.append(dict(result=out,changes=ctl.suffix_changes,hits=ctl.hits))
        confirmed[str(i)]=rows
    roots=dict(flat=f,large_flat=large,fixed=f,guarded=g)
    actual={};changes={}
    for name,i in roots.items():
        p=name in ("fixed","guarded");out,ctl=branch(i,None,p,True)
        actual[name]=out;changes[name]=ctl.suffix_changes
    if frozen!=json.dumps(tree.nodes,sort_keys=True):raise ValueError("Confirmation changed tree")
    return dict(seed=seed,baseline=baseline,**actual,simulations=simulations,
        anchor=dict(kind=ev["kind"],turn=ev["turn"],legal=legal,base=ref,roots=roots,
            flat_means=[mean(SCORE[x["outcome"]] for x in v) for v in flat_train],
            selection=selection,plain_bounds=plain_bounds,plan_bounds=plan_bounds,
            audit=audit,confirmed=confirmed,actual_changes=changes,root_visits=tree.nodes["root"],
            depths=dict(tree.depths),nodes=len(tree.nodes),reused=tree.reused))
