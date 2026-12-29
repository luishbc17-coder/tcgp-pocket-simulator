"""Held-out full matches plus state-matched decision quality, never used for fit."""
from collections import Counter,defaultdict
from pathlib import Path
from random import Random
import hashlib
import json
from tools.analysis290 import summarize as paired_summary,SCORE,OPPONENTS
from tools.analysis310 import validate_state,score_state,average,REFERENCE
from tools.turn310 import EFFECTS,WORLDS,ACTIONS

START=502_000_000
WORKERS=20
GROUPS=25
SIZE=40
N=WORKERS*GROUPS*SIZE
AUDIT_CAP=8
MEMORY_SHA="5414d9ad245f24fed8fe7743d36d677d83d6249f"
MEASURES=("goal_complete","evolved","point_diff","energy","own_stage2")
FROZEN_HASH="94fb9b97baac18944f7beeffbb16a07396678d4bdee4e6c651e79f20e22cd141"


def assert_frozen(path="tools/turn310.py"):
    if hashlib.sha256(Path(path).read_bytes()).hexdigest()!=FROZEN_HASH:
        raise ValueError("Frozen 310 heuristic changed")


def roster(keys,learn):
    panels=(keys[46:76],keys[106:136])
    if any(len(p)!=30 or len(set(p))!=30 for p in panels) or set(panels[0])&set(panels[1]) or set(learn)&set(panels[0]+panels[1]):
        raise ValueError("Reserved roster overlaps fitting")
    return panels


def jobs(worker):
    if not 0<=worker<WORKERS:raise ValueError("Invalid worker")
    cohort,part=divmod(worker,5)
    panel,opp=divmod(cohort,2)
    rng=Random(31500+panel)
    order=list(range(30));shifts=list(range(1,30));rng.shuffle(order);rng.shuffle(shifts)
    matchups=[(order[k%30],order[(k%30+shifts[k//30])%30]) for k in range(110)]
    matchups +=[(i,i) for i in order[:15]]
    rng.shuffle(matchups)
    for k in range(GROUPS):
        i,j=matchups[part*GROUPS+k]
        g=worker*GROUPS+k
        yield panel,opp,i,j,range(START+g*SIZE,START+(g+1)*SIZE)


def valid_row(r):
    if r["old"] not in SCORE or r["new"] not in SCORE:raise ValueError("Invalid game outcome")
    if r["action"] is None:
        if r["old"]!=r["new"] or r["quality"] is not None:raise ValueError("No-action mismatch")
        return
    if r["action"] not in EFFECTS or len(r["quality"])!=2:raise ValueError("Invalid intervention")
    for q in r["quality"]:
        if (set(q)!=set(MEASURES) or q["goal_complete"] not in (0,1) or q["evolved"] not in (0,1)
            or q["evolved"]>q["goal_complete"] or any(type(q[x]) is not int for x in MEASURES)):
            raise ValueError("Invalid turn quality")


def aggregate(items):
    result=paired_summary([(p,o,i,j,[r["seed"],r["old"],r["new"],int(r["action"] is not None)])
                           for p,o,i,j,r in items])
    qrows=[r for *_,r in items if r["action"] is not None]
    if qrows:
        q={key:[sum(r["quality"][k][key] for r in qrows)/len(qrows) for k in (0,1)] for key in MEASURES}
        result["quality"]=dict(states=len(qrows),means=q,delta={key:v[1]-v[0] for key,v in q.items()},
                              goal_better=sum(r["quality"][1]["goal_complete"]>r["quality"][0]["goal_complete"] for r in qrows),
                              goal_worse=sum(r["quality"][1]["goal_complete"]<r["quality"][0]["goal_complete"] for r in qrows),
                              actions=dict(Counter(r["action"] for r in qrows)))
    else:result["quality"]=dict(states=0)
    return result


def report():
    assert_frozen()
    buckets=defaultdict(list);audit=[];auditsim=0;panels=None;learn=None
    for w in range(WORKERS):
        d=json.loads(Path(f"support-{w}.json").read_text())
        if d["reference"]!=REFERENCE or d["memory_sha"]!=MEMORY_SHA or d["rule_sha"]!=FROZEN_HASH:
            raise ValueError("Reference/heuristic changed")
        if w and (d["rosters"]!=panels or d["train"]!=learn):raise ValueError("Roster inconsistency")
        panels,learn=d["rosters"],d["train"]
        if (len(panels)!=2 or any(len(p)!=30 or len(set(p))!=30 for p in panels)
            or set(panels[0])&set(panels[1]) or set(learn)&set(panels[0]+panels[1]) or len(set(learn))!=96):
            raise ValueError("Contaminated evaluation roster")
        rows=d["rows"]
        if len(rows)!=GROUPS*SIZE:raise ValueError("Incomplete paired shard")
        for k,(panel,opp,i,j,seeds) in enumerate(jobs(w)):
            block=rows[k*SIZE:(k+1)*SIZE]
            if [r["seed"] for r in block]!=list(seeds):raise ValueError("Missing seeds")
            for r in block:
                valid_row(r);item=(panel,opp,i,j,r)
                tags=["all",f"panel{panel}",OPPONENTS[opp],f"panel{panel}_{OPPONENTS[opp]}"]
                if r["action"] is not None:tags.extend([r["action"],"ready_now" if r["ready"] else "next_turn","candy" if r["candy"] else "ordinary"])
                for tag in tags:buckets[tag].append(item)
        eligible={r["seed"]:r for r in rows if r["action"] is not None}
        if len(d["audit"])!=min(AUDIT_CAP,len(eligible)) or len({a["seed"] for a in d["audit"]})!=len(d["audit"]):
            raise ValueError("Audit sample incomplete")
        for r in d["audit"]:
            validate_state(r)
            if r["seed"] not in eligible or r["context"]["heuristic"]!=eligible[r["seed"]]["action"]:
                raise ValueError("Audit does not match intervention")
            audit.append((r,score_state(r)))
            auditsim+=WORLDS*len(r["context"]["options"])
    if len(buckets["all"])!=N:raise ValueError("Incomplete global benchmark")
    results={k:aggregate(v) for k,v in buckets.items()}
    all_=results["all"]
    cohorts=[results[f"panel{p}_{o}"] for p in range(2) for o in OPPONENTS]
    q=all_["quality"]
    criteria=dict(positive_score_interval=bool(all_["ci95_exploratory_pp"] and all_["ci95_exploratory_pp"][0]>0),
       every_cohort_nonnegative=all(c["delta_pp"]>=0 for c in cohorts),
       goal_completion_improved=bool(q["states"] and q["delta"]["goal_complete"]>0),
       actual_evolution_improved=bool(q["states"] and q["delta"]["evolved"]>0),
       gain_3_relative_pct=bool(all_["relative_pct"] is not None and all_["relative_pct"]>=3),
       gain_3_pp=all_["delta_pp"]>=3)
    budget=2*N+WORKERS*AUDIT_CAP*WORLDS*len(ACTIONS)
    if 2*N+auditsim>budget:raise ValueError("Budget exceeded")
    out=dict(reference=REFERENCE,rule_sha=FROZEN_HASH,memory_sha=MEMORY_SHA,rosters=panels,train=learn,
       paired_games=N,full_simulations=2*N,audit_simulations=auditsim,max_simulations=budget,
       results=results,state_audit=average(audit),criteria=criteria,fit_on_validation=False,promoted=False,
       limitations=["one early supporter override per game","quality measured on exactly matched first intervention",
       "multiworld audit only states where heuristic intervenes; controlled deck permutations, actual hidden hands fixed",
       "reserved rosters disjoint from fitting, not claimed never tested historically"])
    Path("metrics315.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT315",json.dumps({k:v for k,v in out.items() if k not in ("rosters","train")},allow_nan=False))

if __name__=="__main__":report()
