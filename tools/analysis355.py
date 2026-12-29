"""Compare equal-budget flat teacher and approximate information-set search.
Confirmation is independent of action selection; no deployment or fitting.
"""
from collections import Counter
from statistics import mean
from pathlib import Path
import json
from tools.analysis350 import (jobs as previous_jobs,WORKERS,PER_WORKER,N,ci,valid_terminal,
    MAIN_SHA,NEURAL195_SHA,FROZEN_HASH,assert_frozen)
from tools.teacher350 import KINDS,SCORE,DISCOVERY,CONFIRM,MIN_GAP,MAX_OPTIONS,MAX_DECISIONS
from tools.ismcts355 import InfoTree,ROOT,DEPTH,MIN_ROOT_VISITS
START=582_000_000
def jobs(w):
    for o,i,j,s,k in previous_jobs(w):yield o,i,j,s+10_000_000,k

def score(v):return mean(SCORE[x["outcome"]] for x in v)

def validate_eval(v):
    valid_terminal({k:v[k] for k in ("outcome","points","energy","turn")})
    for phase in ("own","reply"):
        if set(v[phase])!={"points","energy","hand","board"} or any(type(x) is not int for x in v[phase].values()):
            raise ValueError("Bad multi-turn metrics")

def validate(r):
    valid_terminal(r["old"]);valid_terminal(r["new"])
    ds=r["decisions"]
    if len(ds)>MAX_DECISIONS or len(set(d["kind"] for d in ds))!=len(ds) or sorted(set(d["ordinal"] for d in ds))!=[d["ordinal"] for d in ds]:
        raise ValueError("Invalid live decision sequence")
    if not any(d["flat"]!=d["chosen"] for d in ds) and r["old"]!=r["new"]:
        raise ValueError("Identical selected actions diverged")
    for d in ds:
        n=len(d["legal"]);ref=d["base"];flat=d["flat"];chosen=d["chosen"]
        if not 2<=n<=MAX_OPTIONS or not all(0<=i<n for i in (ref,flat,chosen)) or len(d["root"])!=n or len(d["flat_means"])!=n or d["kind"] not in KINDS:
            raise ValueError("Incomplete candidates")
        vs=d["flat_means"]
        best=max(range(n),key=lambda i:(vs[i],i==ref,-i))
        expected=best if vs[best]-vs[ref]>=MIN_GAP-1e-12 else ref
        if expected!=flat:raise ValueError("Flat choice changed")
        tree=InfoTree(n);tree.nodes[ROOT]=d["root"]
        if (any(type(c) is not int or c<MIN_ROOT_VISITS or not 0<=v<=c for c,v in d["root"])
            or sum(c for c,v in d["root"])!=n*DISCOVERY
            or tree.best(ROOT,flat,MIN_ROOT_VISITS)!=chosen
            or sum(d["depths"].values())!=n*DISCOVERY or any(not 1<=int(k)<=DEPTH for k in d["depths"])):
            raise ValueError("Invalid frozen tree")
        if len(d["confirmation"])!=n or any(len(v)!=CONFIRM for v in d["confirmation"]) or len(d["planned"])!=CONFIRM:
            raise ValueError("Missing independent worlds")
        for v in d["confirmation"]+[d["planned"]]:
            for x in v:validate_eval(x)
        if d["simulations"]!=n*(2*DISCOVERY+CONFIRM)+CONFIRM:raise ValueError("Invalid budget")
        if d["nodes"]<1 or not 0<=d["suffix_changes"]<=d["frozen_hits"]<=CONFIRM*(DEPTH-1):
            raise ValueError("Invalid suffix counts")

def metrics(d):
    vals=[score(v) for v in d["confirmation"]];f=d["flat"];c=d["chosen"]
    flat=d["confirmation"][f];new=d["confirmation"][c];planned=d["planned"]
    best=max(vals)
    def paired(a,b,k,phase=None):
        return mean((y[phase][k]-x[phase][k]) if phase else y[k]-x[k] for x,y in zip(a,b))
    return dict(flat=vals[f],tree=vals[c],sequence=score(planned),
        delta=vals[c]-vals[f],sequence_delta=score(planned)-vals[f],
        flat_regret=best-vals[f],tree_regret=best-vals[c],
        near_best_flat=int(best-vals[f]<=.03125+1e-12),near_best_tree=int(best-vals[c]<=.03125+1e-12),
        own_points=paired(flat,new,"points","own"),reply_points=paired(flat,new,"points","reply"),
        reply_energy=paired(flat,new,"energy","reply"),reply_hand=paired(flat,new,"hand","reply"),
        sequence_reply_points=paired(flat,planned,"points","reply"),sequence_reply_energy=paired(flat,planned,"energy","reply"),
        sequence_reply_hand=paired(flat,planned,"hand","reply"),
        critical_better=int(vals[c]-vals[f]>=.10),critical_worse=int(vals[c]-vals[f]<=-.10),
        changes=int(c!=f))

def summarize_decisions(rows,kind=None):
    games=[[metrics(d) for d in r["decisions"] if kind is None or d["kind"]==kind] for r in rows]
    games=[g for g in games if g];ds=[d for g in games for d in g]
    if not ds:return dict(states=0,games=0,changes=0,delta=None,sequence_delta=None,ci95=None,sequence_ci95=None)
    values=lambda key:[mean(d[key] for d in g) for g in games]
    out={k:mean(values(k)) for k in ds[0] if k not in ("critical_better","critical_worse","changes")}
    for k in ("critical_better","critical_worse","changes"):out[k]=sum(d[k] for d in ds)
    return dict(states=len(ds),games=len(games),ci95=ci(values("delta")),sequence_ci95=ci(values("sequence_delta")),**out)

def summarize(rows):
    for r in rows:validate(r)
    q=summarize_decisions(rows);by_kind={k:summarize_decisions(rows,k) for k in KINDS}
    ds=[d for r in rows for d in r["decisions"]]
    actual=[SCORE[r["new"]["outcome"]]-SCORE[r["old"]["outcome"]] for r in rows]
    by_outcome={"unchanged":summarize_decisions([r for r in rows if r["old"]["outcome"]==r["new"]["outcome"]]),
                "changed":summarize_decisions([r for r in rows if r["old"]["outcome"]!=r["new"]["outcome"]])}
    reused=sum(d["reused"] for d in ds);hits=sum(d["frozen_hits"] for d in ds);suffix=sum(d["suffix_changes"] for d in ds)
    depth=Counter()
    for d in ds:depth.update({str(k):v for k,v in d["depths"].items()})
    coverage=q["states"]>=100 and reused>=100 and hits>=30
    action_signal=bool(q["ci95"] and q["delta"]>=.005 and q["ci95"][0]>0)
    sequence_signal=bool(q["sequence_ci95"] and q["sequence_delta"]>=.01 and q["sequence_ci95"][0]>0 and suffix>=15)
    harm=bool(q["ci95"] and q["ci95"][1]<0) or any(v["ci95"] and v["states"]>=15 and v["ci95"][1]<0 for v in by_kind.values())
    verdict="REPLICATE" if coverage and (action_signal or sequence_signal) and not harm else "NO_GO_OR_INCONCLUSIVE"
    return dict(quality=q,by_kind=by_kind,by_actual_outcome=by_outcome,tree_revisits=reused,
        confirmed_tree_hits=hits,confirmed_suffix_changes=suffix,depth_counts=dict(depth),
        actual_delta=mean(actual),actual_ci95=ci(actual),
        actual_wins=[sum(r[k]["outcome"]=="left" for r in rows) for k in ("old","new")],
        same_actual_outcomes=sum(r["old"]["outcome"]==r["new"]["outcome"] for r in rows),
        changes_in_actual_games=sum(any(d["flat"]!=d["chosen"] for d in r["decisions"]) for r in rows),
        coverage_ok=coverage,action_signal=action_signal,sequence_signal=sequence_signal,harm=harm,verdict=verdict,
        continuations=sum(d["simulations"] for d in ds),flat_continuations=sum(r["flat_continuations"] for r in rows))

def report():
    assert_frozen();rows=[];panel=train=None
    for w in range(WORKERS):
        d=json.loads(Path(f"ismcts-{w}.json").read_text())
        if (d["main_sha"]!=MAIN_SHA or d["reference"]!=NEURAL195_SHA or d["rule_sha"]!=FROZEN_HASH or
            len(set(d["panel"]))!=40 or len(set(d["train"]))!=96 or set(d["panel"])&set(d["train"]) or
            (w and (d["panel"]!=panel or d["train"]!=train)) or
            [r["seed"] for r in d["rows"]]!=[s for *_,s,k in jobs(w)]):
            raise ValueError("Shard provenance")
        panel,train=d["panel"],d["train"];rows.extend(d["rows"])
    out=summarize(rows);out.update(reference=NEURAL195_SHA,main_sha=MAIN_SHA,paired_games=N,
        promoted=False,fit_on_evaluation=False,api_calls=0,depth_limit=DEPTH,cap_live_decisions=MAX_DECISIONS,
        discovery_per_action=DISCOVERY,confirmation_per_action=CONFIRM,
        max_simulations=2*N+N*MAX_DECISIONS*(MAX_OPTIONS*(3*DISCOVERY+CONFIRM)+3*CONFIRM),
        limitations=["One-sided approximate information-set tree; frozen opponent policy and known roster",
         "At known public observations up to 3 own decision nodes and 4 half-turns; rollout remainder frozen",
         "Flat and tree discovery equal number of continuations, not equal runtime",
         "All legal candidates at audited boundaries independently evaluated; regret against empirical best, not global optimum",
         "Real matches replan only twice; frozen suffix assessed separately on independent worlds",
         "Fresh seeds on previously benchmarked decks disjoint from fitting; no promotion"])
    out["simulations"]=2*N+out["continuations"]+out["flat_continuations"]
    if out["simulations"]>out["max_simulations"]:raise ValueError("Budget")
    Path("metrics355.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT355",json.dumps(out,allow_nan=False))
if __name__=="__main__":report()
