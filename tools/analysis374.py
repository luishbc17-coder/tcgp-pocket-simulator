"""Validate complete paired schedules and compare decisions independent of match outcome."""
from pathlib import Path
from statistics import mean
from collections import Counter
import json
from tools.analysis360 import jobs as previous_jobs,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH,assert_frozen,WORKERS,N,ci,valid_terminal,validate_eval
from tools.teacher350 import KINDS,SCORE,DISCOVERY,MAX_OPTIONS,MIN_GAP
from tools.ismcts355 import DEPTH
from tools.pairedismcts374 import ARMS,TRAIN_WORLDS,SELECT_WORLDS,VERIFY_WORLDS,score

START=645_000_000
def jobs(w):
    for o,i,j,s,k in previous_jobs(w):yield o,i,j,s+START-592_000_000,k

def pick(values,ref):
    best=max(range(len(values)),key=lambda i:(values[i],i==ref,-i))
    return best if values[best]-values[ref]>=MIN_GAP-1e-12 else ref

def validate(r):
    d=r["anchor"]
    valid_terminal(r["baseline"])
    if d is None:
        if r["simulations"]!=1 or any(r[a]!=r["baseline"] for a in ("flat",*ARMS)):raise ValueError("No-anchor divergence")
        return
    for a in ("flat",*ARMS):validate_eval(r[a])
    n=len(d["legal"]);ref=d["base"];flat=d["flat"]
    if (d["kind"] not in KINDS or not 2<=n<=MAX_OPTIONS or not 0<=ref<n or not 0<=flat<n
        or len(d["flat_means"])!=n or any(not 0<=x<=1 for x in d["flat_means"])
        or pick(d["flat_means"],ref)!=flat or set(d["plans"])!=set(ARMS)):
        raise ValueError("Anchor provenance")
    audit=d["audit"]
    if len(audit)!=n or any(len(v)!=VERIFY_WORLDS for v in audit):raise ValueError("Missing action audit")
    for v in audit:
        for x in v:validate_eval(x)
    budget=2+n*(DISCOVERY+VERIFY_WORLDS)
    for arm in ARMS:
        p=d["plans"][arm];root=p["root"];vs=p["selection_means"]
        if (len(vs)!=n or any(not 0<=v<=1 for v in vs) or root!=pick(vs,flat)
            or len(p["root_visits"])!=n or any(c!=TRAIN_WORLDS or not 0<=v<=c for c,v in p["root_visits"])
            or sum(p["depths"].values())!=n*TRAIN_WORLDS or any(not 1<=int(k)<=DEPTH for k in p["depths"])
            or p["nodes"]<1 or not 0<=p["actual_changes"]<=DEPTH-1):
            raise ValueError("Selection or paired tree violation")
        if set(p["confirmed"])!={str(i) for i in {root,flat}}:raise ValueError("Missing fixed-root control")
        for s,rows in p["confirmed"].items():
            i=int(s)
            if len(rows)!=VERIFY_WORLDS:raise ValueError("Incomplete plan confirmation")
            for w,x in enumerate(rows):
                validate_eval(x["result"])
                if not 0<=x["changes"]<=x["hits"]<=DEPTH-1:raise ValueError("Suffix telemetry")
                if not x["changes"] and x["result"]!=audit[i][w]:raise ValueError("No-change divergence")
        if root==flat and not p["actual_changes"] and r[arm]!=r["flat"]:raise ValueError("Actual divergence")
        budget+=n*(TRAIN_WORLDS+SELECT_WORLDS)+len(p["confirmed"])*VERIFY_WORLDS+1
    if r["simulations"]!=budget:raise ValueError("Simulation accounting")

def crossfit_gap(audit,chosen):
    # Competing action selected on one half, scored on the other, in both directions.
    h=VERIFY_WORLDS//2
    halves=([v[:h] for v in audit],[v[h:] for v in audit])
    gaps=[]
    for discover,confirm in (halves,halves[::-1]):
        best=max(range(len(audit)),key=lambda i:(score(discover[i]),i==chosen,-i))
        gaps.append(score(confirm[best])-score(confirm[chosen]))
    return mean(gaps)

def metrics(r,arm):
    d=r["anchor"];f=d["flat"];ref=d["base"];p=d["plans"][arm];c=p["root"];audit=d["audit"]
    flat=audit[f];root=audit[c];seq=[x["result"] for x in p["confirmed"][str(c)]]
    fixed=[x["result"] for x in p["confirmed"][str(f)]]
    vals=[score(v) for v in audit];delta=score(seq)-vals[f]
    out=dict(base_score=vals[ref],flat_score=vals[f],root_score=vals[c],plan_score=score(seq),
        root_delta=vals[c]-vals[f],plan_delta=delta,plan_vs_base=score(seq)-vals[ref],
        suffix_fixed_root_delta=score(fixed)-vals[f],
        empirical_regret_flat=max(vals)-vals[f],empirical_regret_root=max(vals)-vals[c],
        crossfit_gap_flat=crossfit_gap(audit,f),crossfit_gap_root=crossfit_gap(audit,c),
        root_changed=int(c!=f),suffix_changed_worlds=sum(x["changes"]>0 for x in p["confirmed"][str(c)]),
        hits=sum(x["hits"] for x in p["confirmed"][str(c)]),reused=p["reused"],nodes=p["nodes"],
        critical_better=int(delta>=.10),critical_worse=int(delta<=-.10))
    for phase in ("own","reply"):
        for k in ("points","energy","hand","board"):
            out[phase+"_"+k]=mean(b[phase][k]-a[phase][k] for a,b in zip(flat,seq))
    return out

COUNTS={"root_changed","suffix_changed_worlds","hits","reused","nodes","critical_better","critical_worse"}
def summarize_metrics(arr):
    if not arr:return dict(states=0,plan_delta=None,plan_ci95=None,root_ci95=None)
    out={k:(sum(x[k] for x in arr) if k in COUNTS else mean(x[k] for x in arr)) for k in arr[0]}
    return dict(states=len(arr),plan_ci95=ci([x["plan_delta"] for x in arr]),root_ci95=ci([x["root_delta"] for x in arr]),**out)

def summarize(rows):
    for r in rows:validate(r)
    anchored=[r for r in rows if r["anchor"]]
    arms={}
    for arm in ARMS:
        a=summarize_metrics([metrics(r,arm) for r in anchored])
        a["by_kind"]={k:summarize_metrics([metrics(r,arm) for r in anchored if r["anchor"]["kind"]==k]) for k in KINDS}
        a["same_actual_result"]=summarize_metrics([metrics(r,arm) for r in anchored if r[arm]["outcome"]==r["flat"]["outcome"]])
        actual=[SCORE[r[arm]["outcome"]]-SCORE[r["flat"]["outcome"]] for r in rows]
        a.update(actual_delta=mean(actual),actual_ci95=ci(actual),actual_wins=sum(r[arm]["outcome"]=="left" for r in rows))
        arms[arm]=a
    diff=[metrics(r,"compact")["plan_delta"]-metrics(r,"exact")["plan_delta"] for r in anchored]
    a=arms["compact"]
    harm=bool(a["plan_ci95"] and a["plan_ci95"][1]<0) or any(q["states"]>=15 and q["plan_ci95"] and q["plan_ci95"][1]<0 for q in a["by_kind"].values())
    signal=bool(len(anchored)>=100 and a["plan_ci95"] and a["plan_delta"]>=.005 and a["plan_ci95"][0]>0 and not harm)
    return dict(anchors=len(anchored),games=len(rows),simulations=sum(r["simulations"] for r in rows),
                baseline_wins=sum(r["baseline"]["outcome"]=="left" for r in rows),
                flat_wins=sum(r["flat"]["outcome"]=="left" for r in rows),arms=arms,
                compact_minus_exact=mean(diff) if diff else None,compact_minus_exact_ci95=ci(diff) if diff else None,
                coverage_change_states=sum(bool(metrics(r,"compact")["root_changed"] or metrics(r,"compact")["suffix_changed_worlds"]) for r in anchored),
                verdict="REPLICATE_COMPACT" if signal else "NO_GO_OR_INCONCLUSIVE",promoted=False)

def report():
    assert_frozen();rows=[];panel=train=None
    for w in range(WORKERS):
        d=json.loads(Path(f"pairedtree-{w}.json").read_text())
        if (d["main_sha"]!=MAIN_SHA or d["reference"]!=NEURAL195_SHA or d["rule_sha"]!=FROZEN_HASH or
            len(set(d["panel"]))!=40 or len(set(d["train"]))!=96 or set(d["panel"])&set(d["train"]) or
            (w and (d["panel"]!=panel or d["train"]!=train)) or
            [r["seed"] for r in d["rows"]]!=[s for *_,s,k in jobs(w)]):raise ValueError("Shard provenance")
        panel,train=d["panel"],d["train"];rows.extend(d["rows"])
    out=summarize(rows)
    if any(set(r["plain"])!={"strategic","neural"} or any(x not in SCORE for x in r["plain"].values()) for r in rows):
        raise ValueError("Invalid plain policy baseline")
    out["plain_policy_matches"]={k:dict(wins=sum(r["plain"][k]=="left" for r in rows),score=mean(SCORE[r["plain"][k]] for r in rows),
        compact_delta=mean(SCORE[r["compact"]["outcome"]]-SCORE[r["plain"][k]] for r in rows),
        compact_ci95=ci([SCORE[r["compact"]["outcome"]]-SCORE[r["plain"][k]] for r in rows])) for k in ("strategic","neural")}
    out["simulations"]+=2*len(rows)
    out.update(main_sha=MAIN_SHA,reference=NEURAL195_SHA,training_worlds=TRAIN_WORLDS,selection_worlds=SELECT_WORLDS,
        confirmation_worlds=VERIFY_WORLDS,fit_on_confirmation=False,api_calls=0,
        max_simulations=N*(6+MAX_OPTIONS*(DISCOVERY+VERIFY_WORLDS+2*(TRAIN_WORLDS+SELECT_WORLDS))+4*VERIFY_WORLDS),
        limitations=["One anchor per game, up to two suffix decisions; not exhaustive ISMCTS",
                     "Known-roster hidden partition, uniform sampling approximation, fixed opponents",
                     "Compact keys omit own hand identities for tactical actions; possible aliasing measured empirically",
                     "Empirical regret optimistic; cross-fitted opportunity gap uses independent halves",
                     "Plain Strategic and Neural match-start comparisons are not same-state decision labels",
                     "Fresh seeds on previously benchmarked decks; descriptive intervals; no production promotion"])
    if out["simulations"]>out["max_simulations"]:raise ValueError("Exceeded budget")
    Path("metrics374.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT374",json.dumps(out,allow_nan=False))
if __name__=="__main__":report()
