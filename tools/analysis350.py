"""Pre-registered feasibility gate; evaluation only, not training/promotion."""
from collections import defaultdict,Counter
from pathlib import Path
from math import sqrt
from statistics import mean,stdev
import json
from tools.teacher350 import KINDS,DISCOVERY,CONFIRM,MAX_DECISIONS,MAX_OPTIONS,SCORE,choose_best
from tools.analysis335 import MAIN_SHA,NEURAL195_SHA
from tools.analysis345 import assert_frozen,FROZEN_HASH
START=572_000_000
WORKERS=20
PER_WORKER=8
N=WORKERS*PER_WORKER

def jobs(w):
    if not 0<=w<WORKERS:raise ValueError("Worker")
    for k in range(PER_WORKER):
        i=(w*PER_WORKER+k)%40
        yield w%2,i,(i+1+7*w+3*k)%40,START+w*PER_WORKER+k,k

def ci(xs):
    if len(xs)<2:return None
    m=mean(xs);margin=1.96*stdev(xs)/sqrt(len(xs))
    return [m-margin,m+margin]

def valid_terminal(r):
    if set(r)!={"outcome","points","energy","turn"} or r["outcome"] not in SCORE or any(type(r[k]) is not int for k in ("points","energy","turn")):
        raise ValueError("Bad result")

def validate(r):
    for a in (r["old"],r["new"]):valid_terminal(a)
    ds=r["decisions"]
    if len(ds)>MAX_DECISIONS or len({x["kind"] for x in ds})!=len(ds) or sorted({x["ordinal"] for x in ds})!=[x["ordinal"] for x in ds]:
        raise ValueError("Decision cap")
    if not any(x["baseline"]!=x["chosen"] for x in ds) and r["old"]!=r["new"]:
        raise ValueError("Unaltered policy mismatch")
    for d in ds:
        b,c=d["baseline"],d["chosen"];n=len(d["legal"])
        if (d["kind"] not in KINDS or not 2<=n<=MAX_OPTIONS or not 0<=b<n or not 0<=c<n or
            len(d["discovery"])!=n or any(len(v)!=DISCOVERY for v in d["discovery"]) or
            len(d["confirmation"])!=2 or any(len(v)!=CONFIRM for v in d["confirmation"])):
            raise ValueError("Incomplete decision")
        for vals in d["discovery"]+d["confirmation"]:
            for v in vals:valid_terminal(v)
        if choose_best(d["discovery"],b)!=c:raise ValueError("Choice not frozen discovery only")
        if b==c and d["confirmation"][0]!=d["confirmation"][1]:raise ValueError("Unchanged confirmation differs")
        if d["simulations"]!=n*DISCOVERY+CONFIRM*(1+(b!=c)):raise ValueError("Simulation count")

def delta(d,key="outcome"):
    a,b=d["confirmation"]
    return mean((SCORE[y[key]]-SCORE[x[key]]) if key=="outcome" else y[key]-x[key] for x,y in zip(a,b))

def decision_stats(rows,kind=None):
    groups=[[d for d in r["decisions"] if kind is None or d["kind"]==kind] for r in rows]
    groups=[g for g in groups if g];ds=[d for g in groups for d in g]
    if not ds:return dict(states=0,games=0,changes=0,delta=None,ci95=None)
    vals=[mean(delta(d) for d in g) for g in groups]
    return dict(states=len(ds),games=len(groups),changes=sum(d["chosen"]!=d["baseline"] for d in ds),
        delta=mean(vals),ci95=ci(vals),
        reference_score=mean(mean(SCORE[x["outcome"]] for x in d["confirmation"][0]) for d in ds),
        teacher_score=mean(mean(SCORE[x["outcome"]] for x in d["confirmation"][1]) for d in ds),
        points_delta=mean(delta(d,"points") for d in ds),energy_delta=mean(delta(d,"energy") for d in ds),
        critical_worse=sum(delta(d)<=-.1 for d in ds),critical_better=sum(delta(d)>=.1 for d in ds))

def summarize(rows):
    for r in rows:validate(r)
    qs=decision_stats(rows);by_kind={k:decision_stats(rows,k) for k in KINDS}
    actual=[SCORE[r["new"]["outcome"]]-SCORE[r["old"]["outcome"]] for r in rows]
    actual_ci=ci(actual);repeat=sum(len(r["decisions"])==2 for r in rows)
    enough=qs["changes"]>=20 and sum(v["changes"]>=3 for v in by_kind.values())>=3 and repeat>=20
    signal=qs["delta"] is not None and qs["delta"]>=.01 and qs["ci95"] is not None and qs["ci95"][0]>0
    harm=bool(actual_ci and actual_ci[1]<0) or any(v["ci95"] and v["states"]>=15 and v["ci95"][1]<0 for v in by_kind.values())
    verdict="GO_TO_REPLICATION" if enough and signal and not harm else "STOP_OR_REDIRECT"
    return dict(decisions=qs,by_kind=by_kind,repeat_games=repeat,actual_games=len(rows),
        actual_delta=mean(actual),actual_ci95=actual_ci,actual_wins=[sum(r[k]["outcome"]=="left" for r in rows) for k in ("old","new")],
        actual_average_points=[mean(r[k]["points"] for r in rows) for k in ("old","new")],
        continuations=sum(d["simulations"] for r in rows for d in r["decisions"]),coverage_ok=enough,signal_ok=signal,negative_signal=harm,verdict=verdict)

def report():
    assert_frozen();rows=[];roster=None;train=None
    for w in range(WORKERS):
        d=json.loads(Path(f"teacher-{w}.json").read_text())
        if (d["main_sha"]!=MAIN_SHA or d["reference"]!=NEURAL195_SHA or d["rule_sha"]!=FROZEN_HASH
            or len(set(d["panel"]))!=40 or len(set(d["train"]))!=96 or set(d["panel"])&set(d["train"])
            or (w and (d["panel"]!=roster or d["train"]!=train))
            or d["equivalence"]!=PER_WORKER or [r["seed"] for r in d["rows"]]!=[s for *_,s,k in jobs(w)]):
            raise ValueError("Incomplete or incompatible shard")
        roster,train=d["panel"],d["train"];rows.extend(d["rows"])
    out=summarize(rows);out.update(reference=NEURAL195_SHA,main_sha=MAIN_SHA,paired_games=N,
        baseline_checks=N,fit_on_evaluation=False,promoted=False,cap_decisions=MAX_DECISIONS,
        discovery_worlds=DISCOVERY,confirmation_worlds=CONFIRM,api_calls=0,
        max_simulations=3*N+N*MAX_DECISIONS*(MAX_OPTIONS*DISCOVERY+2*CONFIRM),
        limitations=["Two live decisions per game at existing hooks; not all action sequences",
        "Known opponent roster and approximate uniform hidden-card posterior; no true hidden partition in rollout",
        "Teacher continuation uses frozen policy, not recursive optimal play; limited sample, no promotion",
        "Evaluation roster disjoint from fitting but previously benchmarked; fresh seeds",
        "External APIs not used in the measurable pilot"])
    out["simulations"]=3*N+out["continuations"]
    if out["simulations"]>out["max_simulations"]:raise ValueError("Budget")
    Path("metrics350.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT350",json.dumps(out,allow_nan=False))
if __name__=="__main__":report()
