"""Decision-quality gate for equal-rollout comparison; frozen candidate, fresh seeds."""
from pathlib import Path
from random import Random
from statistics import mean
import json
from tools.replicate384 import (panels,pairs as pairs384,jobs as jobs384,WORKERS as W384,
    COHORTS,production_stats,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH,assert_frozen)
from tools.analysis379 import jobs as jobs379,ci,score,row_metrics,gap
from tools.guarded379 import TRAIN,SELECT,VERIFY
from tools.teacher350 import SCORE,DISCOVERY,MAX_OPTIONS,KINDS
from tools.equalbudget389 import (run,validate,CONTROLS,EXTRA,MATCHED_WORLDS,POLICY_ROLLOUTS_PER_ACTION)

WORKERS=40
PER_COHORT=8
N=WORKERS*PER_COHORT*2
START=681_000_000

def pairs():
    rng=Random(38971)
    old={(i,j) for w in range(W384) for _,i,j,*_ in jobs379(w)}|set(pairs384()[0])
    a=[]
    for i in range(40):
        js=[j for j in range(40) if i!=j and (i,j) not in old and (j,i) not in old]
        a.extend((i,j) for j in rng.sample(js,8))
    b=[(i,j) for i in range(12) for j in range(12) if i!=j]*2
    for i in range(12):
        b.extend((i,j) for j in rng.sample([j for j in range(12) if i!=j],4+(i<8)))
    rng.shuffle(a);rng.shuffle(b)
    assert len(a)==len(b)==320
    return a,b

def jobs(w):
    if not 0<=w<WORKERS:raise ValueError("Worker")
    for p,pairlist in enumerate(pairs()):
        for k in range(PER_COHORT):
            i,j=pairlist[w*PER_COHORT+k]
            yield p,(w+k//4)%2,i,j,START+w*2*PER_COHORT+p*PER_COHORT+k,k

def outcome(r,k):
    return SCORE[r[k]["outcome"]]

def decision_metrics(r,control):
    d=r["anchor"];f=d["roots"]["flat"];g=d["roots"]["guarded"]
    i=r["matched_control"][control];audit=d["audit"]
    plain=audit[i];plan=[x["result"] for x in d["confirmed"][str(g)]]
    delta=score(plan)-score(plain)
    vals=[score(v) for v in audit]
    out=dict(candidate=score(plan),control=score(plain),reference=vals[d["base"]],flat=vals[f],delta=delta,
        critical_better=int(delta>=.10),critical_worse=int(delta<=-.10),
        different_root=int(g!=i),control_root_regret=max(vals)-vals[i],
        guarded_root_regret=max(vals)-vals[g],control_crossfit_gap=gap(audit,i),guarded_crossfit_gap=gap(audit,g),
        changed_worlds=sum(x["changes"]>0 for x in d["confirmed"][str(g)]))
    for phase in ("own","reply"):
        for k in ("points","energy","hand","board"):
            out[phase+"_"+k]=mean(b[phase][k]-a[phase][k] for a,b in zip(plain,plan))
    return out

COUNTS={"critical_better","critical_worse","different_root","changed_worlds"}
def group(rows,control):
    if not rows:return dict(states=0,delta=None,ci95=None)
    m=[decision_metrics(r,control) for r in rows]
    return dict(states=len(rows),ci95=ci([v["delta"] for v in m]),
        **{k:(sum(v[k] for v in m) if k in COUNTS else mean(v[k] for v in m)) for k in m[0]})

def compare(rows,k):
    a=[r for r in rows if r["anchor"]]
    actual=[outcome(r,"guarded")-outcome(r,k) for r in rows]
    return dict(**group(a,k),actual_delta=mean(actual),actual_ci95=ci(actual),
        candidate_wins=sum(r["guarded"]["outcome"]=="left" for r in rows),control_wins=sum(r[k]["outcome"]=="left" for r in rows),
        by_kind={t:group([r for r in a if r["anchor"]["kind"]==t],k) for t in KINDS},
        same_actual_result=group([r for r in a if r["guarded"]["outcome"]==r[k]["outcome"]],k))

def stats(rows):
    a=[r for r in rows if r["anchor"]]
    prior=[row_metrics(r,"guarded") for r in a]
    vs_flat=[x["delta"] for x in prior]
    return dict(games=len(rows),anchors=len(a),simulations=sum(r["simulations"]+r["extra_simulations"]+2 for r in rows),
        wins={k:sum(r[k]["outcome"]=="left" for r in rows) for k in ("baseline","flat","large_flat","fixed","guarded",*CONTROLS)},
        comparisons={k:compare(rows,k) for k in CONTROLS},vs_original_flat=dict(delta=mean(vs_flat) if prior else None,ci95=ci(vs_flat),
        vs_reference=mean(x["vs_reference"] for x in prior) if prior else None,
        critical_better=sum(x["critical_better"] for x in prior),critical_worse=sum(x["critical_worse"] for x in prior)),
        production=production_stats(rows),
        equal_policy_rollouts=sum(len(r["anchor"]["legal"])*POLICY_ROLLOUTS_PER_ACTION for r in a))

def gate(overall,cohorts):
    g=overall["comparisons"]["matched"];u=overall["comparisons"]["unrestricted"];old=overall["vs_original_flat"]
    signal=bool(g["states"]>=500 and g["delta"]>=.005 and g["ci95"][0]>0 and
        old["ci95"] and old["ci95"][0]>0 and all(q["comparisons"]["matched"]["states"]>=240 and
        q["comparisons"]["matched"]["delta"]>=0 for q in cohorts.values()))
    def negative(x):return x["ci95"] is not None and x["ci95"][1]<0
    harmful=negative(u) or any(negative(q) for q in overall["production"].values()) or any(
        v["actual_ci95"] and v["actual_ci95"][1]<0 or any(t["states"]>=15 and negative(t) for t in v["by_kind"].values())
        for v in (g,u))
    return dict(signal=signal,harm=harmful,promoted=False,
        verdict="READY_FOR_OPT_IN_INTEGRATION_TRIAL" if signal and not harmful else "NO_GO_OR_INCONCLUSIVE_EQUAL_BUDGET")

def report():
    assert_frozen();rows=[];by={k:[] for k in COHORTS};panel=train=None
    for w in range(WORKERS):
        d=json.loads(Path(f"equalbudget389-{w}.json").read_text())
        if (d["main_sha"]!=MAIN_SHA or d["reference"]!=NEURAL195_SHA or d["rule_sha"]!=FROZEN_HASH
            or [len(set(p)) for p in d["panels"]]!=[40,12] or len(set(d["train"]))!=96
            or set(d["panels"][0])&set(d["panels"][1]) or set(sum(d["panels"],[]))&set(d["train"])
            or (w and (d["panels"]!=panel or d["train"]!=train))):raise ValueError("Panel provenance")
        panel,train=d["panels"],d["train"]
        schedule=[list(t) for t in jobs(w)]
        if [r["schedule"] for r in d["rows"]]!=schedule or [r["seed"] for r in d["rows"]]!=[t[4] for t in schedule]:
            raise ValueError("Schedule mismatch")
        for r in d["rows"]:
            validate(r)
            if set(r["plain"])!={"strategic","neural"} or any(v not in SCORE for v in r["plain"].values()):raise ValueError("Baseline")
            by[COHORTS[r["schedule"][0]]].append(r)
        rows.extend(d["rows"])
    overall=stats(rows);cohorts={k:stats(v) for k,v in by.items()}
    max_budget=N*(10+MAX_OPTIONS*(DISCOVERY+TRAIN+2*SELECT+VERIFY+EXTRA)+2*VERIFY)
    out=dict(overall=overall,cohorts=cohorts,**gate(overall,cohorts),games=N,simulations=overall["simulations"],
        max_simulations=max_budget,seed_start=START,candidate_sha="0dbf5e627c1212ac60d46c9a4e051a50f1d6bc70035e1f04205747170cc44747",
        policy_rollouts_per_action=POLICY_ROLLOUTS_PER_ACTION,control_selection_worlds=MATCHED_WORLDS,
        candidate_training_worlds=TRAIN,candidate_selection_worlds=SELECT,confirmation_worlds=VERIFY,
        main_sha=MAIN_SHA,reference=NEURAL195_SHA,fit_on_replication=False,api_calls=0,
        limitations=["Equal rollout count, not measured equal wall-clock time",
          "One anchor and two later decision boundaries at most; not globally optimal play",
          "Known-roster approximate information sampling; fixed opponents; same two deck panels with new seed range",
          "Competitive unguarded equal-budget flat control reported independently",
          "No automatic deployment even on a positive result"])
    if out["simulations"]>max_budget:raise ValueError("Exceeded benchmark budget")
    Path("metrics389.json").write_text(json.dumps(out,allow_nan=False))
    brief=lambda q: {**q,"comparisons":{k:{**{z:x for z,x in v.items() if z not in ("by_kind","same_actual_result")},
      "by_kind":{k:{z:x for z,x in t.items() if z in ("states","delta","ci95","critical_better","critical_worse")} for k,t in v["by_kind"].items()},
      "same_actual_result":{k:x for k,x in v["same_actual_result"].items() if k in ("states","delta","ci95")}}
      for k,v in q["comparisons"].items()}}
    print("RESULT389",json.dumps({**out,"overall":brief(overall),"cohorts":{k:brief(v) for k,v in cohorts.items()}},allow_nan=False))
if __name__=="__main__":report()
