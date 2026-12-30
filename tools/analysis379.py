"""Verify budgets, selection provenance, paired quality, and unchanged outcomes."""
from pathlib import Path
from statistics import mean
import json
from tools.analysis374 import (jobs as previous_jobs,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH,assert_frozen,
                               WORKERS,N,ci,valid_terminal,validate_eval,pick)
from tools.teacher350 import KINDS,MAX_OPTIONS,DISCOVERY,SCORE
from tools.ismcts355 import DEPTH
from tools.guarded379 import TRAIN,SELECT,VERIFY,ARMS,guard,MARGIN,ALPHA

START=657_000_000
def jobs(w):
    for o,i,j,s,k in previous_jobs(w):yield o,i,j,s+START-645_000_000,k

def score(v):return mean(SCORE[x["outcome"]] for x in v)

def validate(r):
    d=r["anchor"];valid_terminal(r["baseline"])
    if d is None:
        if r["simulations"]!=1 or any(r[a]!=r["baseline"] for a in ("flat",*ARMS)):raise ValueError("No-anchor divergence")
        return
    for a in ("flat",*ARMS):validate_eval(r[a])
    roots=d["roots"];n=len(d["legal"]);f=roots["flat"];g=roots["guarded"]
    if (not 2<=n<=MAX_OPTIONS or d["kind"] not in KINDS or not 0<=d["base"]<n
        or set(roots)!={"flat",*ARMS} or any(not 0<=i<n for i in roots.values()) or roots["fixed"]!=f
        or len(d["flat_means"])!=n or any(not 0<=x<=1 for x in d["flat_means"])
        or pick(d["flat_means"],d["base"])!=f):raise ValueError("Anchor")
    if set(d["selection"])!={"plain","plan"}:raise ValueError("Selection provenance")
    for label,name in (("plain","large_flat"),("plan","guarded")):
        sel=d["selection"][label]
        if len(sel)!=n or any(len(v)!=SELECT for v in sel):raise ValueError("Selection count")
        i,bounds=guard(sel,f)
        if i!=roots[name] or bounds!=d[label+"_bounds"]:raise ValueError("Selection mismatch")
    if (len(d["root_visits"])!=n or any(c!=TRAIN or not 0<=v<=c for c,v in d["root_visits"])
        or sum(d["depths"].values())!=n*TRAIN or any(not 1<=int(k)<=DEPTH for k in d["depths"])):
        raise ValueError("Tree schedule")
    audit=d["audit"]
    if len(audit)!=n or any(len(v)!=VERIFY for v in audit):raise ValueError("Audit count")
    for v in audit:
        for x in v:validate_eval(x)
    if set(d["confirmed"])!={str(i) for i in {f,g}}:raise ValueError("Missing controls")
    for si,rows in d["confirmed"].items():
        if len(rows)!=VERIFY:raise ValueError("Confirmation count")
        for w,x in enumerate(rows):
            validate_eval(x["result"])
            if not 0<=x["changes"]<=x["hits"]<=DEPTH-1:raise ValueError("Telemetry")
            if not x["changes"] and x["result"]!=audit[int(si)][w]:raise ValueError("No-change diverged")
    if (set(d["actual_changes"])!=set(roots) or any(not 0<=x<=DEPTH-1 for x in d["actual_changes"].values())
        or any(d["actual_changes"][a] for a in ("flat","large_flat"))):raise ValueError("Actual change count")
    if roots["large_flat"]==f and r["large_flat"]!=r["flat"]:raise ValueError("Unchanged flat")
    if not d["actual_changes"]["fixed"] and r["fixed"]!=r["flat"]:raise ValueError("Unchanged fixed")
    if g==f and r["guarded"]!=r["fixed"]:raise ValueError("Identical plan divergence")
    if r["simulations"]!=5+n*(DISCOVERY+TRAIN+2*SELECT+VERIFY)+len(d["confirmed"])*VERIFY:
        raise ValueError("Budget")

def gap(audit,chosen):
    h=VERIFY//2
    halves=([v[:h] for v in audit],[v[h:] for v in audit])
    return mean(score(confirm[max(range(len(audit)),key=lambda i:(score(discover[i]),i==chosen,-i))])-score(confirm[chosen])
                for discover,confirm in (halves,halves[::-1]))

def row_metrics(r,arm):
    d=r["anchor"];f=d["roots"]["flat"];i=d["roots"][arm];audit=d["audit"]
    flat=audit[f];root=audit[i];base=audit[d["base"]]
    details=d["confirmed"][str(i)] if arm!="large_flat" else []
    chosen=[x["result"] for x in details] if details else root
    delta=score(chosen)-score(flat)
    out=dict(flat_score=score(flat),plan_score=score(chosen),delta=delta,vs_reference=score(chosen)-score(base),
        root_delta=score(root)-score(flat),root_changed=int(i!=f),changed_worlds=sum(x["changes"]>0 for x in details),
        critical_better=int(delta>=.10),critical_worse=int(delta<=-.10),
        regret_flat=max(map(score,audit))-score(flat),regret_root=max(map(score,audit))-score(root),
        crossfit_flat=gap(audit,f),crossfit_root=gap(audit,i))
    for phase in ("own","reply"):
        for k in ("points","energy","hand","board"):
            out[phase+"_"+k]=mean(b[phase][k]-a[phase][k] for a,b in zip(flat,chosen))
    return out
COUNTS={"root_changed","changed_worlds","critical_better","critical_worse"}
def group(rows,arm):
    if not rows:return dict(states=0,delta=None,ci95=None)
    m=[row_metrics(r,arm) for r in rows]
    return dict(states=len(m),ci95=ci([x["delta"] for x in m]),root_ci95=ci([x["root_delta"] for x in m]),
                **{k:(sum(x[k] for x in m) if k in COUNTS else mean(x[k] for x in m)) for k in m[0]})
def summarize(rows):
    for r in rows:validate(r)
    anchors=[r for r in rows if r["anchor"]]
    arms={}
    for a in ARMS:
        d=group(anchors,a)
        d["by_kind"]={k:group([r for r in anchors if r["anchor"]["kind"]==k],a) for k in KINDS}
        d["same_actual_result"]=group([r for r in anchors if r[a]["outcome"]==r["flat"]["outcome"]],a)
        actual=[SCORE[r[a]["outcome"]]-SCORE[r["flat"]["outcome"]] for r in rows]
        d.update(actual_wins=sum(r[a]["outcome"]=="left" for r in rows),actual_delta=mean(actual),actual_ci95=ci(actual))
        harm=bool(d["ci95"] and d["ci95"][1]<0) or any(q["states"]>=15 and q["ci95"] and q["ci95"][1]<0 for q in d["by_kind"].values())
        d["replication_candidate"]=bool(len(anchors)>=100 and d["delta"]>=.005 and d["ci95"][0]>0 and not harm and d["actual_delta"]>=-.02)
        arms[a]=d
    dif=[row_metrics(r,"guarded")["delta"]-row_metrics(r,"fixed")["delta"] for r in anchors]
    return dict(anchors=len(anchors),games=len(rows),simulations=sum(r["simulations"] for r in rows),
        baseline_wins=sum(r["baseline"]["outcome"]=="left" for r in rows),flat_wins=sum(r["flat"]["outcome"]=="left" for r in rows),
        arms=arms,guarded_minus_fixed=mean(dif) if dif else None,guarded_minus_fixed_ci95=ci(dif) if dif else None,
        candidates=[a for a in ARMS if arms[a]["replication_candidate"]],promoted=False)
def report():
    assert_frozen();rows=[];panel=train=None
    for w in range(WORKERS):
        d=json.loads(Path(f"guarded-{w}.json").read_text())
        if (d["main_sha"]!=MAIN_SHA or d["reference"]!=NEURAL195_SHA or d["rule_sha"]!=FROZEN_HASH
            or len(set(d["panel"]))!=40 or len(set(d["train"]))!=96 or set(d["panel"])&set(d["train"])
            or (w and (d["panel"]!=panel or d["train"]!=train))
            or [r["seed"] for r in d["rows"]]!=[s for *_,s,k in jobs(w)]):raise ValueError("Shard provenance")
        rows.extend(d["rows"]);panel,train=d["panel"],d["train"]
    out=summarize(rows)
    out.update(main_sha=MAIN_SHA,reference=NEURAL195_SHA,training_worlds=TRAIN,selection_worlds=SELECT,
        confirmation_worlds=VERIFY,min_margin=MARGIN,screen_alpha=ALPHA,fit_on_confirmation=False,api_calls=0,
        max_simulations=N*(5+MAX_OPTIONS*(DISCOVERY+TRAIN+2*SELECT+VERIFY)+2*VERIFY),
        limitations=["Approximate paired normal confidence screening, not a formal guarantee",
         "Previously benchmarked deck panel, fresh seeds, one anchor per match, up to two suffix decisions",
         "Known roster uniform hidden sampling, fixed rival policy, compact key may alias",
         "Action regret audit uses plain continuation, not globally optimal play",
         "Descriptive intervals; replication candidates only, no promotion"])
    if out["simulations"]>out["max_simulations"]:raise ValueError("Budget exceeded")
    Path("metrics379.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT379",json.dumps(out,allow_nan=False))
if __name__=="__main__":report()
