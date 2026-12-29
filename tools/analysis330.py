"""Train a two-objective tactical value model without reserved evaluation data."""
from collections import Counter,defaultdict
from pathlib import Path
import hashlib
import json
import math
import numpy as np
from tools.analysis295 import jobs as old_jobs
from tools.analysis315 import REFERENCE,FROZEN_HASH,assert_frozen
from tools.analysis325 import MEASURES,SCORE
from tools.teach300 import expand
from tools.turn310 import DISCOVERY,WORLDS
from tools.tactics330 import KINDS,MAX_OPTIONS

START=532_000_000
N=4800
WORKERS=20
CAP=12
MEMORY_SHA="61bb08fc11add991aebf5c517ddd8b7c204dd680"
SCHEMA="multiworld-tactical-v1"
RIDGE=.03
MIN_COUNT=50
SCORE_GATE=.05
POINT_GATE=.15


def jobs(worker):
    for o,i,j,ss in old_jobs(worker):yield o,i,j,range(ss.start+70_000_000,ss.stop+70_000_000)


def validate(r):
    e=r["event"];legal=e["legal"]
    if (e["kind"] not in KINDS or not 2<=len(legal)<=MAX_OPTIONS or len(set(legal))!=len(legal)
        or e["selected"] not in legal or len(r["features"])!=len(legal)):
        raise ValueError("Invalid tactical choices")
    for x in r["features"]:expand(x)
    if any(r["features"][legal.index(e["selected"])][1]):raise ValueError("Baseline descriptor should be zero")
    if [w["world"] for w in r["worlds"]]!=list(range(WORLDS)):raise ValueError("Missing worlds")
    for w in r["worlds"]:
        if len(w["results"])!=len(legal):raise ValueError("Missing legal choices")
        for a in w["results"]:
            if a["outcome"] not in SCORE:raise ValueError("Invalid outcome")
            for h in ("own","reply"):
                if set(a[h])!=set(MEASURES) or any(type(v) is not int for v in a[h].values()):
                    raise ValueError("Invalid horizon evaluation")


def means(worlds,index):
    rs=[w["results"][index] for w in worlds]
    return dict(score=sum(SCORE[r["outcome"]] for r in rs)/len(rs),
        **{h+"_"+k:sum(r[h][k] for r in rs)/len(rs) for h in ("own","reply") for k in MEASURES})


def fit(rows):
    if any(r["seed"]%5==0 for r in rows):raise ValueError("Development leakage")
    model={}
    for kind in KINDS:
        x=[];y=[]
        for r in rows:
            if r["event"]["kind"]!=kind:continue
            e=r["event"];base=e["legal"].index(e["selected"]);b=means(r["worlds"],base)
            for idx,_ in enumerate(e["legal"]):
                if idx==base:continue
                a=means(r["worlds"],idx);x.append(expand(r["features"][idx]))
                y.append([a["score"]-b["score"],a["reply_point_diff"]-b["reply_point_diff"]])
        if len(x)<MIN_COUNT:continue
        X=np.asarray(x);Y=np.asarray(y);scale=np.maximum(np.sqrt((X**2).mean(axis=0)),.1);X=X/scale
        coef=np.linalg.solve(X.T@X+RIDGE*len(X)*np.eye(X.shape[1]),X.T@Y)
        if not np.isfinite(coef).all():raise ValueError("Nonfinite fit")
        model[kind]=dict(n=len(X),scale=scale.tolist(),coef=coef.tolist())
    return model


def choose(r,model):
    e=r["event"];base=e["legal"].index(e["selected"])
    if e["kind"] not in model:return base
    m=model[e["kind"]];candidates=[]
    for i,x in enumerate(r["features"]):
        if i==base:continue
        score,points=(expand(x)/np.asarray(m["scale"]))@np.asarray(m["coef"])
        if score>=SCORE_GATE or (score>=0 and points>=POINT_GATE):
            candidates.append((float(score),float(points),-i,i))
    return max(candidates)[-1] if candidates else base


def summarize(rows,model):
    if not rows:return dict(states=0)
    totals=defaultdict(Counter);change=better=worse=crit_ref=crit_new=low=0;deltas=[];pdeltas=[]
    for r in rows:
        e=r["event"];base=e["legal"].index(e["selected"]);indices=range(len(e["legal"]))
        d=[means(r["worlds"][:DISCOVERY],i) for i in indices]
        c=[means(r["worlds"][DISCOVERY:],i) for i in indices]
        best=max(indices,key=lambda i:(d[i]["score"],d[i]["reply_point_diff"],i==base,-i))
        local=max(indices,key=lambda i:(d[i]["reply_point_diff"],d[i]["score"],i==base,-i))
        new=choose(r,model);change+=new!=base
        delta=c[new]["score"]-c[base]["score"];dp=c[new]["reply_point_diff"]-c[base]["reply_point_diff"]
        better+=delta>0;worse+=delta<0
        crit_ref+=d[best]["score"]-d[base]["score"]>=.25 and c[best]["score"]-c[base]["score"]>=.15
        crit_new+=d[best]["score"]-d[new]["score"]>=.25 and c[best]["score"]-c[new]["score"]>=.15
        low+=max(v["score"] for v in d)-min(v["score"] for v in d)<=.1 and max(v["score"] for v in c)-min(v["score"] for v in c)<=.1
        deltas.append(delta);pdeltas.append(dp)
        for name,i in (("reference",base),("learned",new),("discovery_best",best),("discovery_best_local",local)):
            totals[name].update(c[i])
    n=len(rows)
    def interval(values):
        mu=sum(values)/n
        se=math.sqrt(sum((v-mu)**2 for v in values)/(n-1)/n) if n>1 else None
        return [mu-1.96*se,mu+1.96*se] if se is not None else None
    return dict(states=n,changed=change,better=better,worse=worse,critical_reference=crit_ref,critical_learned=crit_new,
        low_spread=low,delta_score=sum(deltas)/n,delta_reply_points=sum(pdeltas)/n,
        score_ci95_exploratory=interval(deltas),reply_points_ci95_exploratory=interval(pdeltas),
        means={k:{m:v/n for m,v in v.items()} for k,v in totals.items()})


def report():
    assert_frozen();learn=None;rows=[];scout=equivalence=simulations=0;seen=set();eligible=Counter();capped=Counter()
    for w in range(WORKERS):
        d=json.loads(Path(f"tactics-{w}.json").read_text())
        if (d["reference"]!=REFERENCE or d["rule_sha"]!=FROZEN_HASH or d["memory_sha"]!=MEMORY_SHA
            or len(set(d["train"]))!=96 or (w and d["train"]!=learn)):
            raise ValueError("Reference mismatch")
        learn=d["train"];seeds={s for *_,ss in jobs(w) for s in ss}
        counts=Counter(r["event"]["kind"] for r in d["rows"])
        if (d["scout"]!=len(seeds) or d["equivalence"]!=12 or set(d["eligible"])!=set(KINDS)
            or any(not 0<=d["eligible"][k]<=len(seeds) or counts[k]!=min(CAP,d["eligible"][k]) for k in KINDS)):
            raise ValueError("Incomplete tactical sample")
        scout+=d["scout"];equivalence+=d["equivalence"];eligible.update(d["eligible"]);capped.update(d["capped"])
        for r in d["rows"]:
            k=(r["seed"],r["event"]["kind"])
            if r["seed"] not in seeds or k in seen:raise ValueError("Invalid or duplicate tactical state")
            validate(r);seen.add(k);rows.append(r);simulations+=WORLDS*len(r["event"]["legal"])
    if scout!=N or equivalence!=240 or not rows:raise ValueError("Incomplete study")
    fitrows=[r for r in rows if r["seed"]%5!=0];dev=[r for r in rows if r["seed"]%5==0]
    if not fitrows or not dev:raise ValueError("Missing training/development split")
    model=fit(fitrows)
    cand=dict(schema=SCHEMA,reference=REFERENCE,rule_sha=FROZEN_HASH,memory_sha=MEMORY_SHA,train=learn,
        models=model,fit_states=len(fitrows),ridge=RIDGE,min_count=MIN_COUNT,score_gate=SCORE_GATE,
        point_gate=POINT_GATE,promoted=False)
    Path("candidate330.json").write_text(json.dumps(cand,allow_nan=False))
    out=dict(schema=SCHEMA,reference=REFERENCE,rule_sha=FROZEN_HASH,memory_sha=MEMORY_SHA,train=learn,
        scout=scout,equivalence=equivalence,eligible=dict(eligible),capped=dict(capped),states=len(rows),
        fit_states=len(fitrows),development_states=len(dev),continuations=simulations,simulations=scout+equivalence+simulations,
        max_simulations=N+240+WORKERS*CAP*len(KINDS)*WORLDS*MAX_OPTIONS,
        model_counts={k:v["n"] for k,v in model.items()},
        development={k:summarize([r for r in dev if r["event"]["kind"]==k],model) for k in KINDS},
        candidate_sha=hashlib.sha256(Path("candidate330.json").read_bytes()).hexdigest(),promoted=False,holdout_fit=False,
        limitations=["existing standard hooks only; special attack paths excluded; >8 options excluded",
            "one change at sampled boundary; full turn then common policy","all legal choices within cap",
            "24 controlled future worlds, actual hands fixed, tracked order manipulations excluded",
            "local objective reply point differential; all other quality metrics separate","development is not holdout"])
    if out["simulations"]>out["max_simulations"]:raise ValueError("Budget exceeded")
    Path("metrics330.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT330",json.dumps({k:v for k,v in out.items() if k!="train"},allow_nan=False))

if __name__=="__main__":report()
