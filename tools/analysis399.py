"""Game-clustered evaluation of new search roots versus the prior frozen continuation."""
import json
from pathlib import Path
from statistics import mean
from tools.analysis389 import jobs as old_jobs,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH,assert_frozen,panels
from tools.analysis379 import ci,valid_terminal,validate_eval,pick
from tools.teacher350 import SCORE,KINDS,MAX_OPTIONS
from tools.guarded379 import TRAIN,SELECT,guard
from tools.rolling399 import CAP,CONFIRM
from ismcts_trial import MAX_ROLLOUTS,ROLLOUTS_PER_ACTION

WORKERS=20
N=160
START=705_000_000

def jobs(w):
    if not 0<=w<WORKERS:raise ValueError("Worker")
    k=0
    for p,o,i,j,_,offset in old_jobs(w):
        if offset>=4:continue
        yield p,o,i,j,START+w*8+k,offset;k+=1
    if k!=8:raise ValueError("Schedule")

def validate(r):
    valid_terminal(r["single"]);valid_terminal(r["rolling"])
    a=r["anchors"]
    if not 0<=len(a)<=CAP or not 1<=r["single_simulations"]<=MAX_ROLLOUTS:raise ValueError("Cap")
    if len(a)<2 and r["single"]!=r["rolling"]:raise ValueError("Single-root parity")
    if [d["turn"] for d in a]!=sorted(set(d["turn"] for d in a)) or [d["ordinal"] for d in a]!=sorted(set(d["ordinal"] for d in a)):
        raise ValueError("Root timing")
    prev=-1
    for i,d in enumerate(a):
        n=len(d["legal"]);ref=d["base"];f=d["flat"]
        if (d["kind"] not in KINDS or not 2<=n<=MAX_OPTIONS or not 0<=ref<n or not 0<=f<n
            or len(d["flat_means"])!=n or any(not 0<=v<=1 for v in d["flat_means"]) or pick(d["flat_means"],ref)!=f
            or len(d["plan_selection"])!=n or any(len(v)!=SELECT for v in d["plan_selection"])
            or not 0<=d["suffix_changes"]<=d["suffix_nodes"]<=2 or d["prefix_records"]<=prev
            or (i==0 and d["prefix_records"]!=0)):
            raise ValueError("Anchor")
        prev=d["prefix_records"]
        best,bounds=guard(d["plan_selection"],f)
        if best!=d["root"] or bounds!=d["bounds"] or len(d["root_visits"])!=n or any(c!=TRAIN or not 0<=v<=c for c,v in d["root_visits"]):
            raise ValueError("Frozen selection")
        if len(d["confirmation"])!=CONFIRM or d["simulations"]!=n*ROLLOUTS_PER_ACTION+3*CONFIRM:raise ValueError("Budget")
        for w in d["confirmation"]:
            if set(w)!={"flat","plan","carry"}:raise ValueError("Confirmation")
            for x in w.values():validate_eval(x)
    if r["simulations"]!=1+sum(d["simulations"] for d in a):raise ValueError("Rollouts")
def local(d):
    v=d["confirmation"]
    get=lambda k:mean(SCORE[x[k]["outcome"]] for x in v)
    p=get("plan");c=get("carry");f=get("flat")
    out=dict(plan=p,carry=c,flat=f,delta=p-c,vs_flat=p-f,critical_better=int(p-c>=.10),critical_worse=int(p-c<=-.10),
        root_changed=int(d["root"]!=d["flat"]),suffix_changes=d["suffix_changes"])
    for phase in ("own","reply"):
        for k in ("points","energy","hand","board"):
            out[phase+"_"+k]=mean(x["plan"][phase][k]-x["carry"][phase][k] for x in v)
    return out

COUNTS={"critical_better","critical_worse","root_changed","suffix_changes"}
def group(rows,later=True,kind=None):
    groups=[[local(d) for d in (r["anchors"][1:] if later else r["anchors"]) if kind is None or d["kind"]==kind] for r in rows]
    groups=[g for g in groups if g]
    if not groups:return dict(states=0,games=0,delta=None,ci95=None)
    all_=[d for g in groups for d in g]
    per_game=lambda k:[mean(d[k] for d in g) for g in groups]
    return dict(states=len(all_),games=len(groups),ci95=ci(per_game("delta")),flat_ci95=ci(per_game("vs_flat")),
        **{k:sum(d[k] for d in all_) if k in COUNTS else mean(per_game(k)) for k in all_[0]})

def summarize(rows):
    for r in rows:validate(r)
    later=group(rows);all_=group(rows,False)
    by_kind={k:group(rows,True,k) for k in KINDS}
    same=group([r for r in rows if r["single"]["outcome"]==r["rolling"]["outcome"]])
    actual=[SCORE[r["rolling"]["outcome"]]-SCORE[r["single"]["outcome"]] for r in rows]
    multi=sum(len(r["anchors"])>=2 for r in rows)
    harm=bool(ci(actual) and ci(actual)[1]<0) or any(q["states"]>=15 and q["ci95"] and q["ci95"][1]<0 for q in by_kind.values())
    signal=bool(later["states"]>=100 and later["games"]>=70 and later["delta"]>=.005 and later["ci95"] and later["ci95"][0]>0)
    return dict(games=len(rows),multi_root_games=multi,all_roots=all_,later_roots=later,by_kind=by_kind,
        same_actual_result=same,actual_wins={k:sum(r[k]["outcome"]=="left" for r in rows) for k in ("single","rolling")},
        actual_delta=mean(actual),actual_ci95=ci(actual),simulations=sum(r["simulations"]+r["single_simulations"] for r in rows),
        elapsed_mean=mean(r["seconds"] for r in rows),root_counts={str(k):sum(len(r["anchors"])==k for r in rows) for k in range(CAP+1)},
        signal=signal,harm=harm,verdict="REPLICATE_ROLLING" if signal and not harm else "NO_GO_OR_INCONCLUSIVE",
        promoted=False)

def report():
    assert_frozen();rows=[];panel=train=None
    for w in range(WORKERS):
        d=json.loads(Path(f"rolling399-{w}.json").read_text())
        if (d["main_sha"]!=MAIN_SHA or d["reference"]!=NEURAL195_SHA or d["rule_sha"]!=FROZEN_HASH
            or [len(set(p)) for p in d["panels"]]!=[40,12] or len(set(d["train"]))!=96
            or set(d["panels"][0])&set(d["panels"][1]) or set(sum(d["panels"],[]))&set(d["train"])
            or (w and (d["panels"]!=panel or d["train"]!=train))):raise ValueError("Provenance")
        panel,train=d["panels"],d["train"]
        schedule=[list(t) for t in jobs(w)]
        if [r["schedule"] for r in d["rows"]]!=schedule or [r["seed"] for r in d["rows"]]!=[t[4] for t in schedule]:
            raise ValueError("Schedule")
        rows.extend(d["rows"])
    out=summarize(rows);out.update(main_sha=MAIN_SHA,reference=NEURAL195_SHA,seed_start=START,max_roots=CAP,
        confirmation_worlds=CONFIRM,rollouts_per_action=ROLLOUTS_PER_ACTION,api_calls=0,
        max_simulations=N*(1+MAX_ROLLOUTS+CAP*(MAX_OPTIONS*ROLLOUTS_PER_ACTION+3*CONFIRM)),
        limitations=["Up to four live roots, no more than one per own turn; only audited action hooks",
            "Later anchors conditional on rolling trajectory; compare carry and new plan in independent paired worlds",
            "Carry control evaluates frozen previous suffix policy, not globally optimal strategy",
            "Known roster approximate hidden sampling; intervals clustered by game; no automatic deployment"])
    if out["simulations"]>out["max_simulations"]:raise ValueError("Budget")
    Path("metrics399.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT399",json.dumps(out,allow_nan=False))
if __name__=="__main__":report()
