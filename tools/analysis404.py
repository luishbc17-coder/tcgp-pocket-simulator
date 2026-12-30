"""Fresh replication plus matched-rollout rolling control with game-clustered intervals."""
import json
from pathlib import Path
from statistics import mean
from tools.analysis399 import validate as validate399,summarize as summarize399,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH,assert_frozen,panels
from tools.analysis389 import jobs as old_jobs
from tools.analysis379 import ci,pick,valid_terminal,validate_eval
from tools.teacher350 import SCORE,KINDS,MAX_OPTIONS
from tools.guarded379 import guard
from tools.rolling399 import CAP,CONFIRM
from tools.rolling404 import MATCHED
from ismcts_trial import MAX_ROLLOUTS,ROLLOUTS_PER_ACTION

WORKERS=40
N=320
START=717_000_000

def jobs(w):
    if not 0<=w<WORKERS:raise ValueError("Worker")
    k=0
    for p,o,i,j,_,offset in old_jobs(w):
        if offset<4:continue
        yield p,o,i,j,START+w*8+k,offset;k+=1
    if k!=8:raise ValueError("Schedule")

def validate(r):
    validate399(r);valid_terminal(r["plain"])
    for d in r["anchors"]:
        n=len(d["legal"]);m=d["equal_control"];sel=m["selection"]
        if len(sel)!=n or any(len(v)!=MATCHED for v in sel):raise ValueError("Matched world budget")
        root,bounds=guard(sel,d["flat"])
        if (root!=m["root"] or bounds!=m["bounds"] or len(m["confirmation"])!=CONFIRM or
            m["simulations"]!=n*MATCHED+CONFIRM):raise ValueError("Matched selection")
        for v in m["confirmation"]:validate_eval(v)
    if r["control_rollouts"]!=sum(a["equal_control"]["simulations"] for a in r["anchors"]):raise ValueError("Matched accounting")
    pr=r["plain_roots"]
    if len(pr)>CAP or [d["turn"] for d in pr]!=sorted(set(d["turn"] for d in pr)):raise ValueError("Plain root cap")
    for d in pr:
        n=len(d["legal"]);ref=d["base"];f=d["flat"]
        if (not 2<=n<=MAX_OPTIONS or d["kind"] not in KINDS or not 0<=ref<n or not 0<=f<n
            or len(d["flat_means"])!=n or pick(d["flat_means"],ref)!=f or len(d["selection"])!=n
            or any(len(v)!=MATCHED for v in d["selection"])):raise ValueError("Plain root")
        if guard(d["selection"],f)!=(d["root"],d["bounds"]) or d["simulations"]!=n*ROLLOUTS_PER_ACTION:raise ValueError("Plain selection")
    if r["plain_rollouts"]!=1+sum(d["simulations"] for d in pr):raise ValueError("Plain budget")
    if (not r["anchors"]) != (not pr):raise ValueError("Coverage parity")
    if not pr and r["plain"]!=r["rolling"]:raise ValueError("No anchor divergence")

def metric(d):
    plan=[v["plan"] for v in d["confirmation"]];flat=d["equal_control"]["confirmation"]
    ps=mean(SCORE[v["outcome"]] for v in plan);fs=mean(SCORE[v["outcome"]] for v in flat);delta=ps-fs
    out=dict(plan=ps,matched=fs,delta=delta,critical_better=int(delta>=.10),critical_worse=int(delta<=-.10),
        different_root=int(d["root"]!=d["equal_control"]["root"]),suffix_changes=d["suffix_changes"])
    for phase in ("own","reply"):
        for k in ("points","energy","hand","board"):
            out[phase+"_"+k]=mean(b[phase][k]-a[phase][k] for a,b in zip(flat,plan))
    return out
COUNTS={"critical_better","critical_worse","different_root","suffix_changes"}
def group(rows,later=True,kind=None):
    groups=[[metric(d) for d in (r["anchors"][1:] if later else r["anchors"]) if kind is None or d["kind"]==kind] for r in rows]
    groups=[g for g in groups if g]
    if not groups:return dict(states=0,games=0,delta=None,ci95=None)
    ds=[d for g in groups for d in g];avg=lambda k:[mean(d[k] for d in g) for g in groups]
    return dict(states=len(ds),games=len(groups),ci95=ci(avg("delta")),
        **{k:sum(d[k] for d in ds) if k in COUNTS else mean(avg(k)) for k in ds[0]})

def stats(rows):
    for r in rows:validate(r)
    replication=summarize399(rows);matched=group(rows);all_=group(rows,False)
    by_kind={k:group(rows,True,k) for k in KINDS}
    same=group([r for r in rows if r["rolling"]["outcome"]==r["plain"]["outcome"]])
    dif=[SCORE[r["rolling"]["outcome"]]-SCORE[r["plain"]["outcome"]] for r in rows]
    return dict(games=len(rows),replication=replication,matched_later=matched,matched_all=all_,by_kind=by_kind,
        same_actual_result=same,actual_wins={k:sum(r[k]["outcome"]=="left" for r in rows) for k in ("single","rolling","plain")},
        actual_delta=mean(dif),actual_ci95=ci(dif),plain_roots=sum(len(r["plain_roots"]) for r in rows),
        simulations=sum(r["simulations"]+r["single_simulations"]+r["control_rollouts"]+r["plain_rollouts"] for r in rows),
        elapsed_mean=mean(r["seconds"] for r in rows))

def gate(overall,cohorts):
    m=overall["matched_later"];r=overall["replication"]
    signal=bool(r["signal"] and not r["harm"] and m["states"]>=200 and m["games"]>=140 and m["delta"]>=.005
        and m["ci95"] and m["ci95"][0]>0 and all(q["matched_later"]["states"]>=100 and
        q["matched_later"]["delta"]>=0 for q in cohorts.values()))
    harm=bool(overall["actual_ci95"] and overall["actual_ci95"][1]<0) or any(
        q["states"]>=15 and q["ci95"] and q["ci95"][1]<0 for q in overall["by_kind"].values())
    return dict(signal=signal,harm=harm,verdict="READY_FOR_ROLLING_OPT_IN_TRIAL" if signal and not harm else "NO_GO_OR_INCONCLUSIVE",
        promoted=False)

def report():
    assert_frozen();rows=[];by=[[],[]];panel=train=None
    for w in range(WORKERS):
        d=json.loads(Path(f"rolling404-{w}.json").read_text())
        if (d["main_sha"]!=MAIN_SHA or d["reference"]!=NEURAL195_SHA or d["rule_sha"]!=FROZEN_HASH
            or [len(set(p)) for p in d["panels"]]!=[40,12] or len(set(d["train"]))!=96
            or set(d["panels"][0])&set(d["panels"][1]) or set(sum(d["panels"],[]))&set(d["train"])
            or (w and (d["panels"]!=panel or d["train"]!=train))):raise ValueError("Provenance")
        panel,train=d["panels"],d["train"]
        schedule=[list(t) for t in jobs(w)]
        if [r["schedule"] for r in d["rows"]]!=schedule or [r["seed"] for r in d["rows"]]!=[t[4] for t in schedule]:raise ValueError("Schedule")
        for r in d["rows"]:by[r["schedule"][0]].append(r)
        rows.extend(d["rows"])
    overall=stats(rows);cohorts={k:stats(v) for k,v in zip(("prior_panel","disjoint_panel"),by)}
    max_budget=N*(2+MAX_ROLLOUTS+CAP*(2*MAX_OPTIONS*ROLLOUTS_PER_ACTION+MAX_OPTIONS*MATCHED+4*CONFIRM))
    out=dict(overall=overall,cohorts=cohorts,**gate(overall,cohorts),seed_start=START,games=N,simulations=overall["simulations"],
        max_simulations=max_budget,max_roots=CAP,rollouts_per_action=ROLLOUTS_PER_ACTION,confirmation_worlds=CONFIRM,
        main_sha=MAIN_SHA,reference=NEURAL195_SHA,fit_on_replication=False,api_calls=0,
        limitations=["Frozen 399, one new root per eligible own turn, up to four",
          "Matched rollout count per action and root cap, not matched wall time or number of legal actions on diverging paths",
          "Same-state comparisons conditional on rolling trajectory and sampled worlds; game-clustered descriptive intervals",
          "Fresh seeds and complementary matchup schedule on the two prior panels; limited later attack/retreat coverage",
          "No automatic deployment"])
    if out["simulations"]>max_budget:raise ValueError("Budget")
    Path("metrics404.json").write_text(json.dumps(out,allow_nan=False))
    brief=lambda q:dict(games=q["games"],matched_later=q["matched_later"],matched_all=q["matched_all"],
        by_kind={k:{a:b for a,b in v.items() if a in ("states","games","delta","ci95","critical_better","critical_worse")} for k,v in q["by_kind"].items()},
        same_actual_result=q["same_actual_result"],actual_wins=q["actual_wins"],actual_delta=q["actual_delta"],actual_ci95=q["actual_ci95"],
        plain_roots=q["plain_roots"],simulations=q["simulations"],elapsed_mean=q["elapsed_mean"],replication={k:v for k,v in q["replication"].items() if k not in ("by_kind","all_roots")})
    print("RESULT404",json.dumps({**out,"overall":brief(overall),"cohorts":{k:brief(q) for k,q in cohorts.items()}},allow_nan=False))
if __name__=="__main__":report()
