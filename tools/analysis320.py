"""Reserved three-policy evaluation. No fit or automatic promotion."""
from collections import Counter,defaultdict
from pathlib import Path
import json
from tools.analysis290 import jobs as old_jobs,summarize,SCORE,OPPONENTS
from tools.analysis315 import (REFERENCE,FROZEN_HASH,assert_frozen,valid_row as valid_first,aggregate as aggregate_first)
from tools.analysis310 import validate_state,score_state,average
from tools.turn310 import EFFECTS,WORLDS,ACTIONS

START=512_000_000
N=40000
WORKERS=20
AUDIT_CAP=12
MEMORY_SHA="ea77e53b5e0705cc170271c44ce3a9da7b264509"


def roster(keys,learn):
    panels=(keys[76:106],keys[192:222])
    prior=keys[46:76]+keys[106:136]+keys[296:326]+keys[16:46]
    if (any(len(p)!=30 or len(set(p))!=30 for p in panels) or set(panels[0])&set(panels[1])
        or set(panels[0]+panels[1])&set(learn+prior)):
        raise ValueError("Reserved roster overlap")
    return panels


def jobs(worker):
    for panel,opp,i,j,seeds in old_jobs(worker):
        yield panel,opp,i,j,range(seeds.start+60_000_000,seeds.stop+60_000_000)


def valid_row(r):
    valid_first(r)
    actions=r["actions"];turns=r["turns"]
    if (r["repeat"] not in SCORE or len(turns)!=len(actions) or sorted(set(turns))!=turns
        or any(a not in EFFECTS for a in actions) or (actions[0] if actions else None)!=r["action"]
        or len(r["end"])!=3 or any(len(e)!=4 or any(type(v) is not int or v<0 for v in e) for e in r["end"])):
        raise ValueError("Invalid repeat evidence")
    if not actions and (r["old"]!=r["new"] or r["end"][0]!=r["end"][1]):
        raise ValueError("Reference unexpectedly diverged")
    if len(actions)<=1 and (r["new"]!=r["repeat"] or r["end"][1]!=r["end"][2]):
        raise ValueError("Repeat unexpectedly diverged")


def aggregate(items):
    first=aggregate_first(items)
    full=summarize([(p,o,i,j,[r["seed"],r["old"],r["repeat"],len(r["actions"])]) for p,o,i,j,r in items])
    marginal=summarize([(p,o,i,j,[r["seed"],r["new"],r["repeat"],max(0,len(r["actions"])-1)]) for p,o,i,j,r in items])
    return dict(first_vs_reference=first,repeat_vs_reference=full,repeat_vs_first=marginal,
                intervention_counts=dict(Counter(str(len(r["actions"])) for *_,r in items)),
                repeated_games=sum(len(r["actions"])>1 for *_,r in items),
                total_interventions=sum(len(r["actions"]) for *_,r in items),
                actions=dict(Counter(a for *_,r in items for a in r["actions"])))


def report():
    assert_frozen();panels=None;learn=None;buckets=defaultdict(list);audit=[];audit_sim=0
    for w in range(WORKERS):
        d=json.loads(Path(f"repeat-{w}.json").read_text())
        if (d["reference"]!=REFERENCE or d["rule_sha"]!=FROZEN_HASH or d["memory_sha"]!=MEMORY_SHA
            or (w and (d["rosters"]!=panels or d["train"]!=learn))):
            raise ValueError("Inconsistent provenance")
        panels,learn=d["rosters"],d["train"]
        if (len(panels)!=2 or any(len(p)!=30 or len(set(p))!=30 for p in panels)
            or len(set(learn))!=96 or set(panels[0])&set(panels[1]) or set(panels[0]+panels[1])&set(learn)):
            raise ValueError("Invalid holdout")
        rows=d["rows"];k=0
        for p,o,i,j,seeds in jobs(w):
            block=rows[k:k+len(seeds)];k+=len(seeds)
            if [r["seed"] for r in block]!=list(seeds):raise ValueError("Seed mismatch")
            for r in block:
                valid_row(r);item=(p,o,i,j,r)
                tags=["all",f"panel{p}",OPPONENTS[o],f"panel{p}_{OPPONENTS[o]}"]
                if len(r["actions"])>1:tags.append("multiple")
                for tag in tags:buckets[tag].append(item)
        if k!=len(rows):raise ValueError("Extra rows")
        eligible={r["seed"]:r for r in rows if len(r["actions"])>1}
        if (len(d["audit"])!=min(AUDIT_CAP,len(eligible)) or len({a["seed"] for a in d["audit"]})!=len(d["audit"])):
            raise ValueError("Incomplete later-state sample")
        for a in d["audit"]:
            validate_state(a);r=eligible[a["seed"]];idx=a["context"]["turn"]
            if idx not in r["turns"][1:] or r["actions"][r["turns"].index(idx)]!=a["context"]["heuristic"]:
                raise ValueError("Audit not a later intervention")
            audit.append((a,score_state(a)));audit_sim+=WORLDS*len(a["context"]["options"])
    if len(buckets["all"])!=N:raise ValueError("Incomplete evaluation")
    results={k:aggregate(v) for k,v in buckets.items()}
    overall=results["all"];full=overall["repeat_vs_reference"];marginal=overall["repeat_vs_first"]
    cohorts=[results[f"panel{p}_{o}"] for p in range(2) for o in OPPONENTS]
    criteria=dict(positive_full_interval=bool(full["ci95_exploratory_pp"] and full["ci95_exploratory_pp"][0]>0),
        every_cohort_full_nonnegative=all(c["repeat_vs_reference"]["delta_pp"]>=0 for c in cohorts),
        positive_marginal_interval=bool(marginal["ci95_exploratory_pp"] and marginal["ci95_exploratory_pp"][0]>0),
        every_cohort_marginal_nonnegative=all(c["repeat_vs_first"]["delta_pp"]>=0 for c in cohorts),
        gain_3_relative_pct=bool(full["relative_pct"] is not None and full["relative_pct"]>=3),
        gain_3_pp=full["delta_pp"]>=3)
    out=dict(reference=REFERENCE,rule_sha=FROZEN_HASH,memory_sha=MEMORY_SHA,rosters=panels,train=learn,
        paired_games=N,full_simulations=3*N,audit_simulations=audit_sim,
        max_simulations=3*N+WORKERS*AUDIT_CAP*WORLDS*len(ACTIONS),
        results=results,later_state_audit=average(audit),criteria=criteria,fit_on_validation=False,promoted=False,
        limitations=["later-state audit only reachability under repeated frozen policy",
            "one later state per sampled game, worlds perturb remaining order and RNG",
            "subgroup conditioning on repeated-policy trajectory is descriptive",
            "new reserved rosters disjoint from recent validation panels and fit, not all history"])
    if out["full_simulations"]+audit_sim>out["max_simulations"]:raise ValueError("Simulation budget exceeded")
    Path("metrics320.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT320",json.dumps({k:v for k,v in out.items() if k not in ("rosters","train")},allow_nan=False))

if __name__=="__main__":report()
