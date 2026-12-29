"""Pre-registered comparison to available main-branch policies: no fit or merge."""
from collections import Counter,defaultdict
from pathlib import Path
from random import Random
import json
from tools.analysis290 import summarize,SCORE,OPPONENTS
from tools.analysis315 import REFERENCE,FROZEN_HASH,assert_frozen,MEASURES
from tools.turn310 import EFFECTS

START=542_000_000
WORKERS=20
GROUPS=25
SIZE=40
N=WORKERS*GROUPS*SIZE
MAIN_SHA="d74945551154d2b45a008dce38108ec22fa71871"
MEMORY_SHA="6f613a3fcba7e5e2596004dee54ad365514d5090"
MODES=("strategic","planning_v0915","neural_195_direct","prior215","candidate320")
NEURAL195_SHA="096a16eec4e606988e59682a71d703f0dc5b5f2294a1f351d0b3a5c5c31cf74c"


def roster(keys,learn):
    panels=(keys[222:242],keys[280:296]+keys[136:140])
    prior=keys[16:106]+keys[106:136]+keys[192:222]+keys[296:326]
    if (any(len(p)!=20 or len(set(p))!=20 for p in panels) or set(panels[0])&set(panels[1])
        or set(panels[0]+panels[1])&set(learn+prior)):
        raise ValueError("Reserved release roster overlap")
    return panels


def jobs(w):
    if not 0<=w<WORKERS:raise ValueError("Invalid worker")
    cohort,part=divmod(w,5);panel,opp=divmod(cohort,2)
    rng=Random(33500+panel);order=list(range(20));shifts=list(range(1,20));rng.shuffle(order);rng.shuffle(shifts)
    pairs=[(order[k%20],order[(k%20+shifts[k//20])%20]) for k in range(105)]
    pairs.extend((i,i) for i in order);rng.shuffle(pairs)
    for k in range(GROUPS):
        i,j=pairs[part*GROUPS+k];g=w*GROUPS+k
        yield panel,opp,i,j,range(START+g*SIZE,START+(g+1)*SIZE)


def valid(r):
    if set(r["results"])!=set(MODES) or any(a not in EFFECTS for a in r["actions"]):raise ValueError("Invalid policy record")
    for v in r["results"].values():
        if (v["outcome"] not in SCORE or len(v["end"])!=4
            or any(type(x) is not int or x<0 for x in v["end"])):raise ValueError("Invalid terminal metrics")
    if not r["actions"]:
        if r["quality"] is not None or r["results"]["prior215"]!=r["results"]["candidate320"]:
            raise ValueError("No-action divergence")
    else:
        if len(r["quality"])!=2:raise ValueError("Missing paired decision")
        for q in r["quality"]:
            if set(q)!=set(MEASURES) or q["goal_complete"] not in (0,1) or q["evolved"] not in (0,1) or q["evolved"]>q["goal_complete"] or any(type(v) is not int for v in q.values()):
                raise ValueError("Invalid action metrics")


def aggregate(items):
    n=len(items);candidate="candidate320"
    comparisons={}
    for m in MODES[:-1]:
        comparisons[m]=summarize([(p,o,i,j,[r["seed"],r["results"][m]["outcome"],r["results"][candidate]["outcome"],
            len(r["actions"]) if m=="prior215" else int(r["results"][m]!=r["results"][candidate])]) for p,o,i,j,r in items])
        if m!="prior215":comparisons[m]["different_terminal_records"]=comparisons[m].pop("interventions")
    terminal={m:dict(zip(("points","opposing_points","turns","remaining_energy"),
        [sum(r["results"][m]["end"][k] for *_,r in items)/n for k in range(4)])) for m in MODES}
    qrows=[r for *_,r in items if r["actions"]]
    quality={"states":len(qrows)}
    if qrows:
        means={k:[sum(r["quality"][j][k] for r in qrows)/len(qrows) for j in (0,1)] for k in MEASURES}
        quality.update(means=means,delta={k:v[1]-v[0] for k,v in means.items()},
                       same_outcome=sum(r["results"]["prior215"]["outcome"]==r["results"][candidate]["outcome"] for r in qrows))
    return dict(n=n,comparisons=comparisons,terminal=terminal,first_decision_quality=quality,
        intervention_counts=dict(Counter(str(len(r["actions"])) for *_,r in items)))


def report():
    assert_frozen();learn=None;panels=None;buckets=defaultdict(list);decks=defaultdict(list)
    for w in range(WORKERS):
        d=json.loads(Path(f"release-{w}.json").read_text())
        if (d["reference"]!=REFERENCE or d["rule_sha"]!=FROZEN_HASH or d["memory_sha"]!=MEMORY_SHA
            or d["main_sha"]!=MAIN_SHA or d["neural195_sha"]!=NEURAL195_SHA
            or (w and (d["rosters"]!=panels or d["train"]!=learn))):
            raise ValueError("Provenance mismatch")
        panels,learn=d["rosters"],d["train"]
        if (len(panels)!=2 or any(len(x)!=20 or len(set(x))!=20 for x in panels) or set(panels[0])&set(panels[1])
            or len(set(learn))!=96 or set(panels[0]+panels[1])&set(learn)):
            raise ValueError("Contaminated holdout")
        rows=d["rows"]
        if len(rows)!=GROUPS*SIZE:raise ValueError("Incomplete shard")
        for k,(p,o,i,j,ss) in enumerate(jobs(w)):
            block=rows[k*SIZE:(k+1)*SIZE]
            if [r["seed"] for r in block]!=list(ss):raise ValueError("Seed mismatch")
            for r in block:
                valid(r);item=(p,o,i,j,r)
                for key in ("all",f"panel{p}",OPPONENTS[o],f"panel{p}_{OPPONENTS[o]}"):buckets[key].append(item)
                decks[(p,i)].append(item)
    if len(buckets["all"])!=N or len(decks)!=40:raise ValueError("Incomplete release study")
    results={k:aggregate(v) for k,v in buckets.items()}
    by_deck={panels[p][i]:aggregate(v) for (p,i),v in decks.items()}
    cohorts=[results[f"panel{p}_{o}"] for p in range(2) for o in OPPONENTS]
    criteria={}
    for m,c in results["all"]["comparisons"].items():
        bad=[v["comparisons"][m]["delta_pp"] for v in by_deck.values()]
        criteria[m]=dict(positive_interval=bool(c["ci95_exploratory_pp"] and c["ci95_exploratory_pp"][0]>0),
            gain_3_relative_pct=bool(c["relative_pct"] is not None and c["relative_pct"]>=3),
            gain_3_pp=c["delta_pp"]>=3,every_cohort_nonnegative=all(v["comparisons"][m]["delta_pp"]>=0 for v in cohorts),
            deck_negative=sum(x<0 for x in bad),deck_loss_at_least_3pp=sum(x<=-3 for x in bad),worst_deck_delta_pp=min(bad))
    out=dict(main_sha=MAIN_SHA,reference=REFERENCE,memory_sha=MEMORY_SHA,rule_sha=FROZEN_HASH,neural195_sha=NEURAL195_SHA,
        rosters=panels,train=learn,paired_groups=N,simulations=N*len(MODES),modes=MODES,
        results=results,by_deck=by_deck,criteria=criteria,promoted=False,fit_on_validation=False,
        limitations=["main branch code default strategic, not proof of deployed live selection",
            "other main choices evaluated: planning_v0915 and neural195_direct; not all selectable policies",
            "match-start pairing across policies, exact checkpoint pairing only prior215/candidate320 first action",
            "40 decks distinct from fitting and recent holdout panels, not necessarily never used historically"])
    Path("metrics335.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT335",json.dumps({k:v for k,v in out.items() if k not in ("rosters","train","by_deck")},allow_nan=False))

if __name__=="__main__":report()
