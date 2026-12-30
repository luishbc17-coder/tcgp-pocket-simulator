"""Frozen search vs flat policies with exactly the same decision rollout count."""
from statistics import mean
from tools.guarded379 import run as frozen_run,guard,TRAIN,SELECT,VERIFY
from tools.teacher350 import SearchController,KINDS,SCORE,DISCOVERY
from tools.ismcts355 import TreeController,run_game
from tools.analysis379 import validate as validate379,validate_eval

EXTRA=TRAIN
MATCHED_WORLDS=TRAIN+SELECT
POLICY_ROLLOUTS_PER_ACTION=DISCOVERY+MATCHED_WORLDS
CONTROLS=("matched","unrestricted")

def unguarded(rows,ref):
    return max(range(len(rows)),key=lambda i:(mean(SCORE[x] for x in rows[i]),i==ref,-i))

def run(args):
    r=frozen_run(args)
    d=r["anchor"]
    if d is None:
        r.update(matched=r["baseline"],unrestricted=r["baseline"],matched_control=None,extra_simulations=0)
        return r
    seed=args[5];seat=(args[6]//2)%2;snapshot=args[-1];captured=[]
    def capture(prefix,record):
        if prefix or captured:raise ValueError("Extra anchor")
        captured.append(record);scout.pick=None
        return record["event"]["selected"],{}
    scout=SearchController(seed,seat,snapshot,pick=capture,first_kind=KINDS[seed%len(KINDS)])
    scout.rng_seed=seed
    replay=run_game(args,scout)
    if replay!=r["baseline"] or len(captured)!=1:raise ValueError("Frozen anchor not reproduced")
    rec=captured[0];ev=rec["event"];legal=ev["legal"]
    if ((ev["kind"],ev["turn"],legal,legal.index(ev["selected"]))!=(d["kind"],d["turn"],d["legal"],d["base"])):
        raise ValueError("Anchor differs")
    def branch(i,w):
        ctl=TreeController(seed,seat,snapshot,[dict(rec,choice=legal[i])],w,None,i,True)
        return run_game(args,ctl)
    # Same synthetic world IDs as tree training and frozen-plan selection.
    # Reuse the plain selection outcomes from 379; evaluate the 48 training
    # worlds with ordinary continuation instead of a tree. No confirmation
    # world enters either selector.
    extra=[[branch(i,2000+w)["outcome"] for w in range(EXTRA)] for i in range(len(legal))]
    combined=[a+b for a,b in zip(d["selection"]["plain"],extra)]
    f=d["roots"]["flat"];matched,bounds=guard(combined,f)
    unrestricted=unguarded(combined,f)
    r.update(matched=branch(matched,None),unrestricted=branch(unrestricted,None),
        matched_control=dict(extra=extra,matched=matched,unrestricted=unrestricted,bounds=bounds),
        extra_simulations=3+len(legal)*EXTRA)
    return r

def validate(r):
    validate379(r)
    d=r["anchor"];m=r["matched_control"]
    if d is None:
        if m is not None or r["extra_simulations"]!=0 or any(r[k]!=r["baseline"] for k in CONTROLS):
            raise ValueError("No-anchor control")
        return
    n=len(d["legal"]);f=d["roots"]["flat"]
    if len(m["extra"])!=n or any(len(v)!=EXTRA or any(x not in SCORE for x in v) for v in m["extra"]):
        raise ValueError("Missing equal-budget rollouts")
    combined=[a+b for a,b in zip(d["selection"]["plain"],m["extra"])]
    if any(len(v)!=MATCHED_WORLDS for v in combined):raise ValueError("Selection budget")
    i,bounds=guard(combined,f)
    if i!=m["matched"] or bounds!=m["bounds"] or unguarded(combined,f)!=m["unrestricted"]:
        raise ValueError("Control selection provenance")
    if r["extra_simulations"]!=3+n*EXTRA:raise ValueError("Extra simulation budget")
    for k in CONTROLS:
        validate_eval(r[k])
        if m[k]==f and r[k]!=r["flat"]:raise ValueError("Same-root control divergence")
        if m[k]==d["roots"]["large_flat"] and r[k]!=r["large_flat"]:raise ValueError("Same large-flat control divergence")
    if m["matched"]==m["unrestricted"] and r["matched"]!=r["unrestricted"]:raise ValueError("Equal control divergence")
