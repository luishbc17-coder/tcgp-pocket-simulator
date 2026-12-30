"""Independent replication of frozen 414 expanded decision coverage."""
from collections import Counter
from pathlib import Path
import json
from tools.analysis389 import jobs as old_jobs
from tools.analysis414 import (stats,gate as original_gate,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH,
    assert_frozen,panels,MAX_BUDGET as ORIGINAL_BUDGET,N as ORIGINAL_N,EXPANDED_CAP,
    ROLLOUTS_PER_ACTION)
WORKERS=40
N=160
START=741_000_000
MAX_BUDGET=N*(ORIGINAL_BUDGET//ORIGINAL_N)

def jobs(w):
    if not 0<=w<WORKERS:raise ValueError("Worker")
    offsets=((0,3),(1,2),(4,7),(5,6))[(w+1)%4];k=0
    for p,o,i,j,_,off in old_jobs(w):
        if off in offsets:
            yield p,o,i,j,START+w*4+k,off;k+=1
    if k!=4:raise ValueError("Schedule")

def gate(q,cohorts):
    preliminary=original_gate(q,cohorts)
    coverage=all(v["expanded"]["turn_rate"] is not None and v["expanded"]["turn_rate"]>=.9 and
        v["expanded"]["evaluated_rate"] is not None and v["expanded"]["evaluated_rate"]>=.9
        for v in [q,*cohorts.values()])
    later=q["later"]
    carry_harm=any(v["states"]>=20 and v["carry_ci95"] and v["carry_ci95"][1]<-.01
        for v in [q["same_turn"],q["after_four"],*q["by_kind"].values()])
    signal=bool(preliminary["signal"] and coverage and later["carry_delta"]>=.005 and
        all(v["later"]["carry_delta"] is not None and v["later"]["carry_delta"]>=0 for v in cohorts.values()))
    harm=bool(preliminary["harm"] or carry_harm)
    return dict(signal=signal,harm=harm,coverage_gate=coverage,
        verdict="READY_FOR_EXPANDED_OPT_IN_TRIAL" if signal and not harm else "NO_GO_OR_INCONCLUSIVE",promoted=False)

def report():
    assert_frozen();rows=[];by=[[],[]];panel=train=None
    for w in range(WORKERS):
        d=json.loads(Path(f"expanded424-{w}.json").read_text())
        if (d["main_sha"]!=MAIN_SHA or d["reference"]!=NEURAL195_SHA or d["rule_sha"]!=FROZEN_HASH
            or [len(set(p)) for p in d["panels"]]!=[40,12] or len(set(d["train"]))!=96
            or set(d["panels"][0])&set(d["panels"][1]) or set(sum(d["panels"],[]))&set(d["train"])
            or (w and (d["panels"]!=panel or d["train"]!=train))):raise ValueError("Provenance")
        panel,train=d["panels"],d["train"];schedule=[list(t) for t in jobs(w)]
        if [r["schedule"] for r in d["rows"]]!=schedule or [r["seed"] for r in d["rows"]]!=[t[4] for t in schedule]:raise ValueError("Schedule")
        for r in d["rows"]:by[r["schedule"][0]].append(r)
        rows.extend(d["rows"])
    if len(rows)!=N or len({r["seed"] for r in rows})!=N:raise ValueError("Game count")
    overall=stats(rows);cohorts={k:stats(v) for k,v in zip(("prior_panel","disjoint_panel"),by)}
    out=dict(overall=overall,cohorts=cohorts,**gate(overall,cohorts),games=N,seed_start=START,
        simulations=overall["simulations"],max_simulations=MAX_BUDGET,max_roots=EXPANDED_CAP,
        rollouts_per_action=ROLLOUTS_PER_ACTION,main_sha=MAIN_SHA,reference=NEURAL195_SHA,
        approved_exploration_run=52696539110,api_calls=0,fit_on_replication=False,
        limitations=["Frozen 414 schedule, evaluator and cap; fresh seeds and complementary matchup/start configurations.",
          "Actual paths and coverage denominators differ, same-state matched rollout budget only.",
          "Known-roster approximate hidden distribution; only eligible implemented hooks, not all legal actions.",
          "No default or automatic production promotion."])
    if out["simulations"]>MAX_BUDGET:raise ValueError("Budget")
    Path("metrics424.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT424",json.dumps(out,allow_nan=False))
if __name__=="__main__":report()
