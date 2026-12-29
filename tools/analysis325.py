"""Learn one small resource-option policy from fresh training states only."""
from collections import Counter,defaultdict
from pathlib import Path
import hashlib
import json
import math
import numpy as np
from tools.analysis295 import jobs as old_jobs
from tools.analysis315 import REFERENCE,FROZEN_HASH,assert_frozen
from tools.turn310 import ACTIONS,EFFECTS,DELEGATE,DISCOVERY,WORLDS,heuristic

START=522_000_000
N=4800
WORKERS=20
MAX_STATES=40
MEMORY_SHA="f3d0a93b49f1947c9be44b24a8333371114de173"
SCHEMA="multiworld-resource-support-v1"
MEASURES=("point_diff","energy","own_stage2","board_count","own_hp","foe_hp","hand_size",
          "hand_pokemon","hand_supporters","remaining_deck")
SCORE={"left":1.,"draw":.5,"right":0.}
RIDGE=16.
MIN_COUNT=50
GATE=.05


def jobs(worker):
    for o,i,j,seeds in old_jobs(worker):
        yield o,i,j,range(seeds.start+60_000_000,seeds.stop+60_000_000)


def features(ctx,action):
    own,foe=ctx["own_board"],ctx["foe_board"]
    hand=ctx["hand_kinds"];deck=ctx["deck_kinds"]
    return [1.,min(ctx["turn"],30)/30,*[v/3 for v in ctx["points"]],
        *[v/10 for v in ctx["hand_sizes"]],*[v/20 for v in ctx["deck_sizes"]],
        len(own)/4,len(foe)/4,sum(m[1] for m in own)/400,sum(m[1] for m in foe)/400,
        sum(m[2] for m in own)/12,sum(m[2] for m in foe)/12,
        *[sum(m[0]==s for m in own)/4 for s in (0,1,2)],
        *[hand.get(k,0)/10 for k in ("pokemon","supporter","item","tool")],
        *[deck.get(k,0)/20 for k in ("pokemon","supporter","item","tool")],
        ctx["hand_effects"].get("rare_candy",0)/3,
        float(ctx["goal"] is not None),ctx["completion_probability"].get(action,0.),
        (len(ctx["options"])-1)/4]


def validate(row):
    c=row["context"];opts=c["options"];probs=c["completion_probability"]
    if (not 2<=len(opts)<=len(ACTIONS) or opts[0]!=DELEGATE or len(set(opts))!=len(opts)
        or not set(opts)<=set(ACTIONS) or c["heuristic"]!=DELEGATE or heuristic(probs)!=DELEGATE
        or c["subtype"]!=("no_stage2_goal" if c["goal"] is None else "low_completion")
        or set(probs)!=(set() if c["goal"] is None else set(opts)-{DELEGATE})
        or any(not isinstance(v,(int,float)) or not math.isfinite(v) or not -1e-12<=v<=1+1e-12 for v in probs.values())
        or not np.isfinite(features(c,opts[1])).all()):
        raise ValueError("Invalid public options")
    if [w["world"] for w in row["worlds"]]!=list(range(WORLDS)):raise ValueError("Missing worlds")
    for w in row["worlds"]:
        if set(w["results"])!=set(opts):raise ValueError("Missing option comparison")
        for r in w["results"].values():
            if (set(r)!=set(MEASURES)|{"outcome"} or r["outcome"] not in SCORE
                or any(type(r[k]) is not int for k in MEASURES)):
                raise ValueError("Invalid outcome")


def means(worlds,action):
    rr=[w["results"][action] for w in worlds]
    return {"score":sum(SCORE[r["outcome"]] for r in rr)/len(rr),
            **{k:sum(r[k] for r in rr)/len(rr) for k in MEASURES}}


def fit(rows):
    if any(r["seed"]%5==0 for r in rows):raise ValueError("Development leakage")
    model={}
    for a in EFFECTS:
        rr=[r for r in rows if a in r["context"]["options"]]
        if len(rr)<MIN_COUNT:continue
        x=np.asarray([features(r["context"],a) for r in rr],dtype=float)
        y=np.asarray([means(r["worlds"],a)["score"]-means(r["worlds"],DELEGATE)["score"] for r in rr])
        w=np.linalg.solve(x.T@x+RIDGE*np.eye(x.shape[1]),x.T@y)
        model[a]=dict(n=len(rr),weights=w.tolist())
    return model


def choose(ctx,model):
    ranked={a:float(np.dot(model[a]["weights"],features(ctx,a))) for a in ctx["options"] if a in model}
    if not ranked:return DELEGATE
    a=max(ranked,key=lambda k:(ranked[k],-ACTIONS.index(k)))
    return a if ranked[a]>=GATE else DELEGATE


def summarize(rows,model):
    if not rows:return dict(states=0)
    totals=defaultdict(Counter);actions=Counter();best_actions=Counter();critical_ref=critical_model=low=0
    changes=0;deltas=[]
    for r in rows:
        ctx=r["context"];opts=ctx["options"]
        d={a:means(r["worlds"][:DISCOVERY],a) for a in opts}
        c={a:means(r["worlds"][DISCOVERY:],a) for a in opts}
        best=max(opts,key=lambda a:(d[a]["score"],-ACTIONS.index(a)))
        selected=choose(ctx,model);changes+=selected!=DELEGATE
        actions[selected]+=1;best_actions[best]+=1
        critical_ref+=d[best]["score"]-d[DELEGATE]["score"]>=.25 and c[best]["score"]-c[DELEGATE]["score"]>=.15
        critical_model+=d[best]["score"]-d[selected]["score"]>=.25 and c[best]["score"]-c[selected]["score"]>=.15
        low+=max(v["score"] for v in d.values())-min(v["score"] for v in d.values())<=.10 and max(v["score"] for v in c.values())-min(v["score"] for v in c.values())<=.10
        for label,a in (("reference",DELEGATE),("learned",selected),("discovery_best",best)):
            totals[label].update(c[a])
        deltas.append(c[selected]["score"]-c[DELEGATE]["score"])
    n=len(rows);delta=sum(deltas)/n;se=math.sqrt(sum((v-delta)**2 for v in deltas)/(n-1)/n) if n>1 else None
    return dict(states=n,changed=changes,means={k:{m:v/n for m,v in vals.items()} for k,vals in totals.items()},
        learned_delta_score=delta,ci95_exploratory=[delta-1.96*se,delta+1.96*se] if se is not None else None,
        critical_reference=critical_ref,critical_learned=critical_model,low_spread=low,
        selected_actions=dict(actions),discovery_best_actions=dict(best_actions))


def report():
    assert_frozen();learn=None;rows=[];scout=eligible=sims=0;seen=set()
    for w in range(WORKERS):
        d=json.loads(Path(f"resource-{w}.json").read_text())
        if (d["reference"]!=REFERENCE or d["rule_sha"]!=FROZEN_HASH or d["memory_sha"]!=MEMORY_SHA
            or len(set(d["train"]))!=96 or (w and d["train"]!=learn)):
            raise ValueError("Reference provenance mismatch")
        learn=d["train"];seeds={s for *_,ss in jobs(w) for s in ss}
        if (d["scout"]!=len(seeds) or not 0<=d["eligible"]<=len(seeds)
            or len(d["rows"])!=min(MAX_STATES,d["eligible"])):
            raise ValueError("Incomplete scout or sample")
        scout+=d["scout"];eligible+=d["eligible"]
        for r in d["rows"]:
            if r["seed"] not in seeds or r["seed"] in seen:raise ValueError("Duplicate or out-of-range state")
            validate(r);seen.add(r["seed"]);rows.append(r);sims+=WORLDS*len(r["context"]["options"])
    if scout!=N or not rows:raise ValueError("Empty or incomplete study")
    fitrows=[r for r in rows if r["seed"]%5!=0];dev=[r for r in rows if r["seed"]%5==0]
    if not fitrows or not dev:raise ValueError("Missing development partition")
    model=fit(fitrows)
    groups={k:summarize([r for r in dev if r["context"]["subtype"]==k],model)
            for k in ("no_stage2_goal","low_completion")}
    groups["competing_options"]=summarize([r for r in dev if len(r["context"]["options"])>=3],model)
    candidate=dict(schema=SCHEMA,reference=REFERENCE,rule_sha=FROZEN_HASH,memory_sha=MEMORY_SHA,
        train=learn,weights=model,gate=GATE,ridge=RIDGE,min_count=MIN_COUNT,fit_states=len(fitrows),promoted=False)
    Path("candidate325.json").write_text(json.dumps(candidate,allow_nan=False))
    out=dict(schema=SCHEMA,reference=REFERENCE,rule_sha=FROZEN_HASH,memory_sha=MEMORY_SHA,train=learn,
        scout=scout,eligible=eligible,states=len(rows),fit_states=len(fitrows),development_states=len(dev),
        continuations=sims,simulations=scout+sims,max_simulations=N+WORKERS*MAX_STATES*WORLDS*len(ACTIONS),
        model_counts={a:v["n"] for a,v in model.items()},development=summarize(dev,model),groups=groups,
        promoted=False,holdout_fit=False,candidate_sha=hashlib.sha256(Path("candidate325.json").read_bytes()).hexdigest(),
        limitations=["resource decisions where frozen evolution rule delegates; four draw options plus normal sequence",
            "fit uses only training roster and seeds not divisible by 5; dev not a reserved benchmark",
            "independent confirmation worlds evaluate discovery best; not global best",
            "resource metrics are descriptive and not combined arbitrarily"])
    if out["simulations"]>out["max_simulations"]:raise ValueError("Budget exceeded")
    Path("metrics325.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT325",json.dumps({k:v for k,v in out.items() if k!="train"},allow_nan=False))

if __name__=="__main__":report()
