"""Compare supporter decisions with independent discovery/confirmation worlds."""
from collections import Counter,defaultdict
from pathlib import Path
import json
import math
from tools.analysis295 import jobs as old_jobs
from tools.analysis300 import REFERENCE
from tools.turn310 import ACTIONS,DELEGATE,DISCOVERY,CONFIRM,WORLDS,MAX_STATES,heuristic

START=492_000_000
SHIFT=30_000_000
WORKERS=20
N=4800
SCORE={"left":1.,"draw":.5,"right":0.}
MEASURES=("score","win","goal_complete","evolved","point_diff","energy","own_stage2")
MEMORY_SHA="7964dfb6c3e1145393d8c93b450331db56bddda9"


def jobs(worker):
    for opp,i,j,ss in old_jobs(worker):
        yield opp,i,j,range(ss.start+SHIFT,ss.stop+SHIFT)


def means(worlds,action):
    rows=[w["results"][action] for w in worlds]
    return dict(score=sum(SCORE[r["outcome"]] for r in rows)/len(rows),
                win=sum(r["outcome"]=="left" for r in rows)/len(rows),
                **{k:sum(r[k] for r in rows)/len(rows) for k in MEASURES[2:]})


def validate_state(row):
    ctx=row["context"];opts=ctx["options"];probs=ctx["completion_probability"]
    if (not 2<=len(opts)<=len(ACTIONS) or opts[0]!=DELEGATE or len(set(opts))!=len(opts)
        or not set(opts)<=set(ACTIONS) or set(probs)!=set(opts)-{DELEGATE}
        or any(not isinstance(v,(float,int)) or not math.isfinite(v) or not -1e-12<=v<=1+1e-12 for v in probs.values())
        or ctx["heuristic"]!=heuristic(probs) or not ctx["goal"]["targets"]):
        raise ValueError("Invalid public decision options")
    if [w["world"] for w in row["worlds"]]!=list(range(WORLDS)):raise ValueError("Missing worlds")
    for w in row["worlds"]:
        if set(w["results"])!=set(opts):raise ValueError("Unpaired world alternatives")
        for r in w["results"].values():
            if (r["outcome"] not in SCORE or r["goal_complete"] not in (0,1) or r["evolved"] not in (0,1)
                or r["evolved"]>r["goal_complete"] or any(type(r[k]) is not int for k in MEASURES[4:])):
                raise ValueError("Invalid decision outcome")


def score_state(row):
    opts=row["context"]["options"]
    d={a:means(row["worlds"][:DISCOVERY],a) for a in opts}
    c={a:means(row["worlds"][DISCOVERY:],a) for a in opts}
    best=max(opts,key=lambda a:(d[a]["score"],d[a]["goal_complete"],d[a]["evolved"],-ACTIONS.index(a)))
    goal_best=max(opts,key=lambda a:(d[a]["goal_complete"],d[a]["evolved"],d[a]["score"],-ACTIONS.index(a)))
    h=row["context"]["heuristic"]
    # Selection is always on discovery worlds. All reported deltas are
    # measured on disjoint confirmation worlds, not hindsight on those worlds.
    gap=d[best]["score"]-d[DELEGATE]["score"]
    confirmed=c[best]["score"]-c[DELEGATE]["score"]
    return dict(best=best,goal_best=goal_best,heuristic=h,discovery=d,confirmation=c,
        discovery_spread=max(v["score"] for v in d.values())-min(v["score"] for v in d.values()),
        confirmation_spread=max(v["score"] for v in c.values())-min(v["score"] for v in c.values()),
        critical_reference=gap>=.25 and confirmed>=.15,
        critical_heuristic=(d[best]["score"]-d[h]["score"]>=.25 and c[best]["score"]-c[h]["score"]>=.15))


def average(rows):
    n=len(rows)
    if not n:return dict(states=0)
    metrics={}
    for name in ("reference","heuristic","discovery_score_best","discovery_goal_best"):
        vals=[]
        for row,s in rows:
            action={"reference":DELEGATE,"heuristic":s["heuristic"],
                    "discovery_score_best":s["best"],"discovery_goal_best":s["goal_best"]}[name]
            vals.append(s["confirmation"][action])
        metrics[name]={k:sum(v[k] for v in vals)/n for k in MEASURES}
    diffs=[s["confirmation"][s["heuristic"]]["score"]-s["confirmation"][DELEGATE]["score"] for _,s in rows]
    delta=sum(diffs)/n
    se=math.sqrt(sum((v-delta)**2 for v in diffs)/(n-1)/n) if n>1 else None
    return dict(states=n,metrics=metrics,critical_reference=sum(s["critical_reference"] for _,s in rows),
                critical_heuristic=sum(s["critical_heuristic"] for _,s in rows),
                low_spread_states=sum(s["discovery_spread"]<=.10 and s["confirmation_spread"]<=.10 for _,s in rows),
                heuristic_matches_discovery_best=sum(s["best"]==s["heuristic"] for _,s in rows),
                reference_matches_discovery_best=sum(s["best"]==DELEGATE for _,s in rows),
                score_opportunity={name:metrics["discovery_score_best"]["score"]-metrics[name]["score"]
                                   for name in ("reference","heuristic")},
                goal_opportunity={name:metrics["discovery_goal_best"]["goal_complete"]-metrics[name]["goal_complete"]
                                   for name in ("reference","heuristic")},
                heuristic_delta_score=delta,heuristic_delta_score_ci95_state_exploratory=[delta-1.96*se,delta+1.96*se] if se is not None else None,
                action_best=dict(Counter(s["best"] for _,s in rows)),
                action_heuristic=dict(Counter(s["heuristic"] for _,s in rows)))


def report():
    rows=[];eligible=total=simulations=0;roster=None;state_seen=set();groups=defaultdict(list)
    for w in range(WORKERS):
        d=json.loads(Path(f"turn-{w}.json").read_text())
        if (d["reference"]!=REFERENCE or d["memory_sha"]!=MEMORY_SHA or len(d["train"])!=96
           or len(set(d["train"]))!=96 or (w and roster!=d["train"])):raise ValueError("Reference/roster mismatch")
        roster=d["train"]
        seeds={s for _,_,_,ss in jobs(w) for s in ss}
        if d["scout_games"]!=len(seeds) or not 0<=d["eligible_games"]<=len(seeds):
            raise ValueError("Invalid scout count")
        total+=d["scout_games"];eligible+=d["eligible_games"]
        if len(d["rows"])!=min(MAX_STATES,d["eligible_games"]):raise ValueError("Sample cap mismatch")
        for r in d["rows"]:
            if r["seed"] not in seeds or r["seed"] in state_seen:raise ValueError("Invalid sampled seed")
            state_seen.add(r["seed"])
            validate_state(r)
            s=score_state(r);rows.append((r,s))
            for tag in ("ready_now" if r["context"]["goal"]["ready"] else "next_turn",
                        "candy" if r["context"]["goal"]["candy"] else "ordinary",
                        "competing_supporters" if len(r["context"]["options"])>=3 else "single_supporter",
                        "strategic" if w<10 else "planning"):
                groups[tag].append((r,s))
            simulations+=WORLDS*len(r["context"]["options"])
    if total!=N or not rows:raise ValueError("Incomplete or empty study")
    budget=N+WORKERS*MAX_STATES*WORLDS*len(ACTIONS)
    if simulations+total>budget:raise ValueError("Budget exceeded")
    result=dict(reference=REFERENCE,memory_sha=MEMORY_SHA,train=roster,scout_games=total,
        eligible_games=eligible,compared_states=len(rows),continuations=simulations,simulations=total+simulations,
        max_simulations=budget,discovery_worlds=DISCOVERY,confirmation_worlds=CONFIRM,results=average(rows),
        groups={k:average(v) for k,v in groups.items()},promoted=False,holdout_fit=False,
        limitations=["early draw supporter versus ordinary deferred sequence only",
            "controlled deck permutation and future RNG; both actual hands held fixed",
            "exclude tracked top-deck manipulation; not complete posterior of hidden information",
            "confirmation after discovery selection, not global best; finite worlds and training rosters",
            "critical/low-spread thresholds descriptive, not proof of equivalent or forced results",
            "goal completion and competitive outcome separate, no arbitrary composite"])
    Path("metrics310.json").write_text(json.dumps(result,allow_nan=False))
    print("RESULT310",json.dumps({k:v for k,v in result.items() if k!="train"},allow_nan=False))

if __name__=="__main__":report()
