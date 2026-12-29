"""One isolated follow-up; evaluation only. Fixed root and actual suffix."""
from pathlib import Path
from statistics import mean
from collections import Counter
import json
from tools.analysis355 import (jobs as previous_jobs,validate_eval,valid_terminal,MAIN_SHA,NEURAL195_SHA,
    FROZEN_HASH,assert_frozen,WORKERS,PER_WORKER,N,ci)
from tools.ismcts355 import DEPTH
from tools.teacher350 import SCORE,KINDS,MAX_OPTIONS,DISCOVERY,MIN_GAP
from tools.suffix360 import TRAIN_WORLDS,VERIFY_WORLDS
START=592_000_000

def jobs(w):
    for o,i,j,s,k in previous_jobs(w):yield o,i,j,s+10_000_000,k

def validate(r):
    d=r["anchor"]
    if d is None:
        valid_terminal(r["old"]);valid_terminal(r["new"])
        if r["old"]!=r["new"] or r["simulations"]!=1:raise ValueError("No anchor changed")
        return
    validate_eval(r["old"]);validate_eval(r["new"])
    n=len(d["legal"]);ref=d["baseline"];root=d["root"]
    if d["kind"] not in KINDS or not 2<=n<=MAX_OPTIONS or not 0<=ref<n or not 0<=root<n or len(d["flat_means"])!=n:
        raise ValueError("Anchor")
    v=d["flat_means"];best=max(range(n),key=lambda i:(v[i],i==ref,-i))
    if root!=(best if v[best]-v[ref]>=MIN_GAP-1e-12 else ref):raise ValueError("Root not frozen flat policy")
    if (len(d["root_visits"])!=n or any(c!=(TRAIN_WORLDS if i==root else 0) or not 0<=v<=c for i,(c,v) in enumerate(d["root_visits"]))
        or sum(d["depths"].values())!=TRAIN_WORLDS or any(not 1<=int(x)<=DEPTH for x in d["depths"])):
        raise ValueError("Fixed root violated")
    rr=d["confirmation"]
    if (len(rr)!=VERIFY_WORLDS or d["changes"]!=sum(x["changes"] for x in rr) or d["hits"]!=sum(x["hits"] for x in rr)
        or any(not 0<=x["changes"]<=x["hits"]<=DEPTH-1 for x in rr)
        or not 0<=d["actual_changes"]<=DEPTH-1 or r["simulations"]!=3+n*DISCOVERY+TRAIN_WORLDS+2*VERIFY_WORLDS):
        raise ValueError("Budget or suffix counts")
    for x in rr:
        validate_eval(x["old"]);validate_eval(x["new"])
        if not x["changes"] and x["old"]!=x["new"]:raise ValueError("Unchanged confirmation diverged")
    if not d["actual_changes"] and r["old"]!=r["new"]:raise ValueError("Unchanged actual diverged")

def metrics(d):
    rr=d["confirmation"];sc=lambda r,k:SCORE[r[k]["outcome"]]
    a=mean(sc(r,"old") for r in rr);b=mean(sc(r,"new") for r in rr)
    out=dict(reference=a,suffix=b,delta=b-a,
        changed_worlds=sum(r["changes"]>0 for r in rr),critical_better=int(b-a>=.10),critical_worse=int(b-a<=-.10))
    for phase in ("own","reply"):
        for k in ("points","energy","hand","board"):
            out[phase+"_"+k]=mean(r["new"][phase][k]-r["old"][phase][k] for r in rr)
    return out

def summarize_group(ds):
    if not ds:return dict(states=0,delta=None,ci95=None)
    m=[metrics(d) for d in ds];out={k:mean(x[k] for x in m) for k in m[0] if k not in ("changed_worlds","critical_better","critical_worse")}
    return dict(states=len(ds),ci95=ci([x["delta"] for x in m]),**out,
        changed_worlds=sum(x["changed_worlds"] for x in m),critical_better=sum(x["critical_better"] for x in m),
        critical_worse=sum(x["critical_worse"] for x in m))

def summarize(rows):
    for r in rows:validate(r)
    ds=[r["anchor"] for r in rows if r["anchor"] is not None]
    all_=summarize_group(ds);changed=summarize_group([d for d in ds if d["changes"]])
    by_kind={k:summarize_group([d for d in ds if d["kind"]==k]) for k in KINDS}
    actual=[SCORE[r["new"]["outcome"]]-SCORE[r["old"]["outcome"]] for r in rows]
    # This is a deliberately limited go/no-go. The conditional subgroup is
    # informative but can't authorize promotion.
    coverage=all_["states"]>=100 and changed["states"]>=20 and sum(d["changes"] for d in ds)>=100
    positive=bool(all_["ci95"] and all_["delta"]>=.005 and all_["ci95"][0]>0)
    harm=bool(all_["ci95"] and all_["ci95"][1]<0) or any(q["ci95"] and q["states"]>=15 and q["ci95"][1]<0 for q in by_kind.values())
    verdict="REPLICATE_SUFFIX" if coverage and positive and not harm else "FREEZE_TREE_AND_REDIRECT"
    return dict(quality=all_,changed_states=changed,by_kind=by_kind,
        by_actual_outcome={k:summarize_group([r["anchor"] for r in rows if r["anchor"] and (r["old"]["outcome"]==r["new"]["outcome"])==same]) for k,same in [("unchanged",True),("changed",False)]},
        actual_delta=mean(actual),actual_ci95=ci(actual),
        actual_wins=[sum(r[k]["outcome"]=="left" for r in rows) for k in ("old","new")],
        actual_suffix_changes=sum(d["actual_changes"] for d in ds),actual_changed_games=sum(d["actual_changes"]>0 for d in ds),
        confirmation_suffix_changes=sum(d["changes"] for d in ds),confirmation_hits=sum(d["hits"] for d in ds),
        coverage_ok=coverage,signal_ok=positive,harm=harm,verdict=verdict,simulations=sum(r["simulations"] for r in rows))

def report():
    assert_frozen();rows=[];panel=train=None
    for w in range(WORKERS):
        d=json.loads(Path(f"suffix-{w}.json").read_text())
        if (d["main_sha"]!=MAIN_SHA or d["reference"]!=NEURAL195_SHA or d["rule_sha"]!=FROZEN_HASH or
            len(set(d["panel"]))!=40 or len(set(d["train"]))!=96 or set(d["panel"])&set(d["train"]) or
            (w and (d["panel"]!=panel or d["train"]!=train)) or
            [r["seed"] for r in d["rows"]]!=[s for *_,s,k in jobs(w)]):
            raise ValueError("Shard provenance")
        panel,train=d["panel"],d["train"];rows.extend(d["rows"])
    out=summarize(rows);out.update(reference=NEURAL195_SHA,main_sha=MAIN_SHA,paired_games=N,
        promoted=False,fit_on_confirmation=False,api_calls=0,training_worlds=TRAIN_WORLDS,
        independent_worlds=VERIFY_WORLDS,max_simulations=N*(3+MAX_OPTIONS*DISCOVERY+TRAIN_WORLDS+2*VERIFY_WORLDS),
        limitations=["First eligible flat-teacher action fixed in both policies; not full two-search policy 350",
         "One-sided approximate tree; same known-roster assumptions as 355, up to two later decisions",
         "Independent sequence quality measured conditional on frozen flat root; no claims of global optimality",
         "No promotion; fresh seeds on prior evaluation decks; conditional subgroup diagnostic only"])
    if out["simulations"]>out["max_simulations"]:raise ValueError("Budget")
    Path("metrics360.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT360",json.dumps(out,allow_nan=False))
if __name__=="__main__":report()
