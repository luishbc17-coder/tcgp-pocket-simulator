"""Frozen stage-379 replication on different matchups and a disjoint deck panel."""
from collections import Counter
from pathlib import Path
from random import Random
from statistics import mean
import json
from tools.analysis335 import roster
from tools.analysis379 import (jobs as old_jobs,validate,summarize,group,row_metrics,ci,MAIN_SHA,
                               NEURAL195_SHA,FROZEN_HASH,assert_frozen)
from tools.guarded379 import TRAIN,SELECT,VERIFY,MARGIN,ALPHA
from tools.teacher350 import SCORE,DISCOVERY,MAX_OPTIONS

WORKERS=20
PER_COHORT=8
N=WORKERS*PER_COHORT*2
START=669_000_000
COHORTS=("prior_panel","disjoint_panel")

def panels(keys,learn):
    previous=sum(roster(keys,learn),[])
    # These positions are outside the previous 40-deck release panel and
    # the 96 training signatures. A disjoint panel, not a claim that no
    # earlier experiment ever evaluated these lists.
    disjoint=keys[140:144]+keys[242:248]+keys[326:328]
    if len(set(disjoint))!=12 or set(disjoint)&set(previous+learn):raise ValueError("Panel overlap")
    return previous,disjoint

def pairs():
    rng=Random(38491)
    old={(i,j) for w in range(WORKERS) for _,i,j,*_ in old_jobs(w)}
    prior=[]
    for i in range(40):
        choices=[j for j in range(40) if i!=j and (i,j) not in old and (j,i) not in old]
        prior.extend((i,j) for j in rng.sample(choices,4))
    rng.shuffle(prior)
    # Every first deck appears 13 or 14 times; use all directed non-mirror
    # pairs once before drawing the remaining pairs.
    disjoint=[(i,j) for i in range(12) for j in range(12) if i!=j]
    for i in range(12):
        choices=[j for j in range(12) if i!=j]
        disjoint.extend((i,j) for j in rng.sample(choices,2+(i<4)))
    rng.shuffle(disjoint)
    assert len(prior)==len(disjoint)==160
    return prior,disjoint

def jobs(w):
    if not 0<=w<WORKERS:raise ValueError("Worker")
    for p,pairlist in enumerate(pairs()):
        for k in range(PER_COHORT):
            i,j=pairlist[w*PER_COHORT+k]
            yield p,(w+k//4)%2,i,j,START+w*2*PER_COHORT+p*PER_COHORT+k,k

def production_stats(rows):
    comparisons={}
    for k in ("strategic","neural"):
        dif=[SCORE[r["guarded"]["outcome"]]-SCORE[r["plain"][k]] for r in rows]
        comparisons[k]=dict(wins=sum(r["plain"][k]=="left" for r in rows),delta=mean(dif),ci95=ci(dif))
    return comparisons

def check_rows(rows):
    for r in rows:
        validate(r)
        if set(r["plain"])!={"strategic","neural"} or any(x not in SCORE for x in r["plain"].values()):
            raise ValueError("Plain baseline")

def stats(rows):
    q=summarize(rows);anchors=[r for r in rows if r["anchor"]]
    dif=[row_metrics(r,"guarded")["delta"]-row_metrics(r,"large_flat")["delta"] for r in anchors]
    actual=[SCORE[r["guarded"]["outcome"]]-SCORE[r["large_flat"]["outcome"]] for r in rows]
    q["guarded_vs_large_flat"]=dict(states=len(dif),delta=mean(dif) if dif else None,ci95=ci(dif),
                                    actual_delta=mean(actual),actual_ci95=ci(actual))
    q["production"]=production_stats(rows)
    return q

def decision(overall,cohorts):
    guarded=overall["arms"]["guarded"];comparison=overall["guarded_vs_large_flat"]
    replicated=bool(guarded["states"]>=250 and guarded.get("replication_candidate") and
        all(q["arms"]["guarded"]["states"]>=100 and q["arms"]["guarded"]["delta"]>=0 for q in cohorts.values()))
    advantage=bool(comparison["ci95"] and comparison["delta"]>=.005 and comparison["ci95"][0]>0)
    harmful=bool(guarded["actual_ci95"] and guarded["actual_ci95"][1]<0) or any(
        d["ci95"] and d["ci95"][1]<0 for d in overall["production"].values())
    # A candidate for an opt-in integration trial only, not a production promotion.
    return dict(replicated=replicated,beats_large_flat=advantage,confirmed_match_harm=harmful,
        verdict="READY_FOR_OPT_IN_INTEGRATION_TRIAL" if replicated and advantage and not harmful else
                "REPLICATED_BUT_NEEDS_COMPUTE_CONTROL" if replicated and not harmful else "NO_GO_OR_INCONCLUSIVE",
        promoted=False)

def report():
    assert_frozen();rows=[];by={k:[] for k in COHORTS};panel=train=None
    for w in range(WORKERS):
        d=json.loads(Path(f"replicate384-{w}.json").read_text())
        if (d["main_sha"]!=MAIN_SHA or d["reference"]!=NEURAL195_SHA or d["rule_sha"]!=FROZEN_HASH
            or [len(set(p)) for p in d["panels"]]!=[40,12] or len(set(d["train"]))!=96
            or set(d["panels"][0])&set(d["panels"][1]) or set(sum(d["panels"],[]))&set(d["train"])
            or (w and (d["panels"]!=panel or d["train"]!=train))):raise ValueError("Panel provenance")
        panel,train=d["panels"],d["train"]
        schedule=[list(t) for t in jobs(w)]
        if [r["schedule"] for r in d["rows"]]!=schedule or [r["seed"] for r in d["rows"]]!=[t[4] for t in schedule]:
            raise ValueError("Shard schedule")
        check_rows(d["rows"])
        for r in d["rows"]:by[COHORTS[r["schedule"][0]]].append(r)
        rows.extend(d["rows"])
    overall=stats(rows);cohorts={k:stats(v) for k,v in by.items()}
    out=dict(overall=overall,cohorts=cohorts,**decision(overall,cohorts),
        seed_start=START,games=len(rows),simulations=overall["simulations"]+2*len(rows),
        max_simulations=N*(7+MAX_OPTIONS*(DISCOVERY+TRAIN+2*SELECT+VERIFY)+2*VERIFY),
        training_worlds=TRAIN,selection_worlds=SELECT,confirmation_worlds=VERIFY,
        margin=MARGIN,alpha=ALPHA,reference=NEURAL195_SHA,main_sha=MAIN_SHA,fit_on_replication=False,api_calls=0,
        limitations=["Frozen 379 search, one anchor and up to two suffix decisions per game",
          "Disjoint panel from 379 and training, not guaranteed never used in earlier tests",
          "Known roster approximate hidden sampling; fixed rivals; descriptive state-level intervals",
          "Production comparisons at match start, not same-state labels",
          "No automatic deployment, even if all gates pass"])
    if out["simulations"]>out["max_simulations"]:raise ValueError("Budget")
    Path("metrics384.json").write_text(json.dumps(out,allow_nan=False))
    # Keep the complete diagnostic artifact, compact top-level log for review.
    brief=lambda q:dict(anchors=q["anchors"],games=q["games"],simulations=q["simulations"],
      arms={a:{k:v for k,v in m.items() if k not in ("by_kind","same_actual_result")} |
                 {"by_kind":{k:{z:v for z,v in x.items() if z in ("states","delta","ci95","critical_better","critical_worse")} for k,x in m["by_kind"].items()},
                  "same_actual_result":{k:v for k,v in m["same_actual_result"].items() if k in ("states","delta","ci95")}}
            for a,m in q["arms"].items()},baseline_wins=q["baseline_wins"],flat_wins=q["flat_wins"],
      guarded_vs_large_flat=q["guarded_vs_large_flat"],production=q["production"])
    print("RESULT384",json.dumps({**out,"overall":brief(overall),"cohorts":{k:brief(v) for k,v in cohorts.items()}},allow_nan=False))
if __name__=="__main__":report()
