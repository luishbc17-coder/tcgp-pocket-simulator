"""Frozen transfer to Neural195Direct, reserved repeated panel, new seeds."""
from collections import Counter,defaultdict
from pathlib import Path
from random import Random
import json
from tools.analysis315 import FROZEN_HASH,assert_frozen,valid_row,aggregate
from tools.analysis335 import MAIN_SHA,NEURAL195_SHA
from tools.analysis310 import validate_state,score_state,average
from tools.analysis290 import OPPONENTS
from tools.turn310 import EFFECTS,WORLDS,ACTIONS

START=552_000_000
WORKERS=24
GROUPS=50
SIZE=40
N=WORKERS*GROUPS*SIZE
FIRST_CAP=6
LATER_CAP=4
MEMORY_SHA="0ad0ec2fe08c26425a26aa8616b1d79cb2c44ba5"


def roster(keys,learn,neural_train):
    panels=(keys[46:76],keys[106:136],keys[76:106],keys[192:222])
    all_=sum(panels,[])
    if (any(len(p)!=30 or len(set(p))!=30 for p in panels) or len(set(all_))!=120
        or set(all_)&set(learn) or set(all_)&set(neural_train) or not set(neural_train)<=set(learn)):
        raise ValueError("Reserved transfer roster overlaps fitting")
    return panels


def jobs(w):
    if not 0<=w<WORKERS:raise ValueError("Invalid worker")
    cohort,part=divmod(w,3);panel,opp=divmod(cohort,2)
    rng=Random(34000+panel);order=list(range(30));shifts=list(range(1,30));rng.shuffle(order);rng.shuffle(shifts)
    schedule=[(order[k%30],order[(k%30+shifts[k//30])%30]) for k in range(120)]
    schedule.extend((i,i) for i in order);rng.shuffle(schedule)
    for k in range(GROUPS):
        i,j=schedule[part*GROUPS+k];g=w*GROUPS+k
        yield panel,opp,i,j,range(START+g*SIZE,START+(g+1)*SIZE)


def valid(r):
    valid_row(r)
    acts=r["actions"];turns=r["turns"]
    if (len(acts)!=len(turns) or any(a not in EFFECTS for a in acts) or sorted(set(turns))!=turns
        or (acts[0] if acts else None)!=r["action"] or len(r["end"])!=2
        or any(len(e)!=4 or any(type(v) is not int or v<0 for v in e) for e in r["end"])):
        raise ValueError("Invalid transfer action detail")
    if not acts and r["end"][0]!=r["end"][1]:raise ValueError("No-action terminal divergence")


def aggregate_full(rows):
    r=aggregate(rows)
    r["total_interventions"]=sum(len(x["actions"]) for *_,x in rows)
    r["repeated_games"]=sum(len(x["actions"])>1 for *_,x in rows)
    r["first_decision_same_outcome"]=sum(bool(x["actions"]) and x["old"]==x["new"] for *_,x in rows)
    r["terminal_means"]={k:[sum(o["end"][j][i] for *_,o in rows)/len(rows) for j in (0,1)]
                         for i,k in enumerate(("points","opposing_points","turns","remaining_energy"))}
    return r


def validate_audits(d):
    rows=d["rows"];first={r["seed"]:r for r in rows if r["actions"]}
    later={s:r for s,r in first.items() if len(r["actions"])>1}
    out={}
    for name,cap,pool in (("first",FIRST_CAP,first),("later",LATER_CAP,later)):
        rr=d["audit"][name]
        if len(rr)!=min(cap,len(pool)) or len({a["seed"] for a in rr})!=len(rr):raise ValueError("Audit reservoir mismatch")
        for a in rr:
            validate_state(a);r=pool[a["seed"]];t=a["context"]["turn"]
            if t not in (r["turns"][:1] if name=="first" else r["turns"][1:]) or r["actions"][r["turns"].index(t)]!=a["context"]["heuristic"]:
                raise ValueError("Audit boundary mismatch")
        out[name]=rr
    return out


def report():
    assert_frozen();learn=None;neural_train=None;panels=None;buckets=defaultdict(list);deck=defaultdict(list)
    audit=defaultdict(list);audit_sim=0
    for w in range(WORKERS):
        d=json.loads(Path(f"transfer-{w}.json").read_text())
        if (d["reference"]!=NEURAL195_SHA or d["main_sha"]!=MAIN_SHA or d["memory_sha"]!=MEMORY_SHA
            or d["rule_sha"]!=FROZEN_HASH or (w and (d["rosters"]!=panels or d["train"]!=learn or d["neural_train"]!=neural_train))):
            raise ValueError("Transfer provenance mismatch")
        panels,learn,neural_train=d["rosters"],d["train"],d["neural_train"]
        all_=sum(panels,[])
        if (len(panels)!=4 or any(len(p)!=30 for p in panels) or len(set(all_))!=120 or len(set(learn))!=96
            or len(set(neural_train))!=64 or set(all_)&set(learn) or not set(neural_train)<=set(learn)):
            raise ValueError("Invalid holdout rosters")
        rows=d["rows"]
        if len(rows)!=GROUPS*SIZE:raise ValueError("Missing rows")
        for k,(p,o,i,j,ss) in enumerate(jobs(w)):
            block=rows[k*SIZE:(k+1)*SIZE]
            if [r["seed"] for r in block]!=list(ss):raise ValueError("Seed mismatch")
            for r in block:
                valid(r);item=(p,o,i,j,r)
                for key in ("all",f"panel{p}",OPPONENTS[o],f"panel{p}_{OPPONENTS[o]}"):buckets[key].append(item)
                deck[(p,i)].append(item)
        for name,rr in validate_audits(d).items():
            for a in rr:audit[name].append((a,score_state(a)));audit_sim+=WORLDS*len(a["context"]["options"])
    if len(buckets["all"])!=N or len(deck)!=120:raise ValueError("Incomplete benchmark")
    results={k:aggregate_full(v) for k,v in buckets.items()}
    by_deck={panels[p][i]:aggregate_full(v) for (p,i),v in deck.items()}
    overall=results["all"];cohorts=[results[f"panel{p}_{o}"] for p in range(4) for o in OPPONENTS]
    loss=[v["delta_pp"] for v in by_deck.values()]
    criteria=dict(positive_interval=bool(overall["ci95_exploratory_pp"] and overall["ci95_exploratory_pp"][0]>0),
        all_cohorts_nonnegative=all(v["delta_pp"]>=0 for v in cohorts),
        gain_3_relative_pct=bool(overall["relative_pct"] is not None and overall["relative_pct"]>=3),
        gain_3_pp=overall["delta_pp"]>=3,negative_decks=sum(v<0 for v in loss),
        deck_loss_at_least_3pp=sum(v<=-3 for v in loss),worst_deck_delta_pp=min(loss))
    out=dict(reference=NEURAL195_SHA,main_sha=MAIN_SHA,memory_sha=MEMORY_SHA,rule_sha=FROZEN_HASH,
        rosters=panels,train=learn,neural_train=neural_train,paired_games=N,full_simulations=2*N,audit_simulations=audit_sim,
        max_simulations=2*N+WORKERS*(FIRST_CAP+LATER_CAP)*WORLDS*len(ACTIONS),
        results=results,by_deck=by_deck,audits={k:average(audit[k]) for k in ("first","later")},criteria=criteria,
        promoted=False,fit_on_validation=False,
        limitations=["uses all 120 reserved deck signatures from 315 and 320, with independent new seeds; not unseen rosters",
          "frozen overlay and checkpoint; no fitting or switching policy by deck",
          "first checkpoint exact comparison; multiworld audits resume common repeated overlay after target",
          "only early supporter decisions, not exhaustive turn search"])
    if out["full_simulations"]+audit_sim>out["max_simulations"]:raise ValueError("Budget exceeded")
    Path("metrics340.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT340",json.dumps({k:v for k,v in out.items() if k not in ("rosters","train","neural_train","by_deck")},allow_nan=False))

if __name__=="__main__":report()
