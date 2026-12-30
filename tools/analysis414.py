"""Coverage and action-level quality, frozen evaluator, paired fresh games."""
from collections import Counter
from pathlib import Path
from statistics import mean
import json
from tools.analysis389 import jobs as old_jobs
from tools.analysis404 import MAIN_SHA,NEURAL195_SHA,FROZEN_HASH,assert_frozen,panels,metric
from tools.analysis399 import local as carry_metric
from tools.analysis379 import ci,pick,valid_terminal,validate_eval
from tools.teacher350 import SCORE,KINDS,MAX_OPTIONS
from tools.guarded379 import TRAIN,SELECT,guard
from tools.rolling399 import CAP,CONFIRM
from tools.rolling404 import MATCHED
from tools.expanded414 import EXPANDED_CAP,TACTICAL
from ismcts_trial import ROLLOUTS_PER_ACTION
WORKERS=32
N=128
START=729_000_000
ELIGIBLE=("root","suffix","delegate","cap")
SKIPS=("unsafe","no_reference","option_limit")
MAX_BUDGET=N*(2+CAP*MAX_OPTIONS*ROLLOUTS_PER_ACTION+
    EXPANDED_CAP*(MAX_OPTIONS*(ROLLOUTS_PER_ACTION+MATCHED)+4*CONFIRM))

def jobs(w):
    if not 0<=w<WORKERS:raise ValueError("Worker")
    chosen=((0,3),(1,2),(4,7),(5,6))[w%4];k=0
    for p,o,i,j,_,off in old_jobs(w):
        if off in chosen:
            yield p,o,i,j,START+w*4+k,off;k+=1
    if k!=4:raise ValueError("Schedule")

def check_trace(anchors,hooks,cap,audit):
    if len(anchors)>cap:raise ValueError("Root cap")
    if [h["ordinal"] for h in hooks]!=sorted(set(h["ordinal"] for h in hooks)):raise ValueError("Hook ordering")
    roots=[h for h in hooks if h["status"]=="root"]
    if [(a["ordinal"],a["turn"],a["kind"],len(a["legal"])) for a in anchors]!=[
        (h["ordinal"],h["turn"],h["kind"],h["options"]) for h in roots]:raise ValueError("Coverage mismatch")
    for h in hooks:
        if h["kind"] not in KINDS or h["status"] not in ELIGIBLE+SKIPS or h["options"]<2:raise ValueError("Invalid hook")
        if h["status"] in ELIGIBLE and h["options"]>MAX_OPTIONS:raise ValueError("Option cap")
    if sum(a["suffix_nodes"] for a in anchors)!=sum(h["status"]=="suffix" for h in hooks):
        raise ValueError("Suffix coverage")
    turn_kinds={};previous=-1
    for a in anchors:
        n=len(a["legal"]);k=a["kind"];ref=a["base"];f=a["flat"];t=a["turn"]
        prior=turn_kinds.setdefault(t,set());category=k if k in TACTICAL else "general"
        if (k not in KINDS or not 2<=n<=MAX_OPTIONS or not 0<=ref<n or not 0<=f<n or
            len(a["flat_means"])!=n or any(not 0<=v<=1 for v in a["flat_means"]) or pick(a["flat_means"],ref)!=f or
            len(a["plan_selection"])!=n or any(len(v)!=SELECT for v in a["plan_selection"]) or
            not 0<=a["suffix_changes"]<=a["suffix_nodes"]<=2 or a["prefix_records"]<=previous or
            (previous==-1 and a["prefix_records"]!=0)):raise ValueError("Anchor trace")
        previous=a["prefix_records"]
        if audit:
            if a["same_turn"]!=bool(prior) or category in prior:raise ValueError("Repeated category in turn")
        elif prior:raise ValueError("Four root turn")
        prior.add(category)
        if guard(a["plan_selection"],f)!=(a["root"],a["bounds"]) or len(a["root_visits"])!=n or any(
            c!=TRAIN or not 0<=v<=c for c,v in a["root_visits"]):raise ValueError("Frozen selection")
        if len(a["confirmation"])!=(CONFIRM if audit else 0) or a["simulations"]!=n*ROLLOUTS_PER_ACTION+(3*CONFIRM if audit else 0):
            raise ValueError("Audit budget")
        if audit:
            for v in a["confirmation"]:
                if set(v)!={"flat","plan","carry"}:raise ValueError("Confirmation")
                for x in v.values():validate_eval(x)
            m=a["equal_control"];sel=m["selection"]
            if len(sel)!=n or any(len(v)!=MATCHED for v in sel) or guard(sel,f)!=(m["root"],m["bounds"]) or len(m["confirmation"])!=CONFIRM or m["simulations"]!=n*MATCHED+CONFIRM:
                raise ValueError("Matched control")
            for v in m["confirmation"]:validate_eval(v)

def validate(r):
    valid_terminal(r["expanded"]);valid_terminal(r["four"])
    a=r["anchors"];f=r["four_anchors"]
    check_trace(a,r["hooks"],EXPANDED_CAP,True);check_trace(f,r["four_hooks"],CAP,False)
    if (r["simulations"]!=1+sum(x["simulations"] for x in a) or r["four_rollouts"]!=1+sum(x["simulations"] for x in f)
        or r["control_rollouts"]!=sum(x["equal_control"]["simulations"] for x in a)):raise ValueError("Accounting")
    if not a and (f or r["expanded"]!=r["four"]):raise ValueError("No-root divergence")

def coverage(rows,key):
    traces=[r[key] for r in rows];hs=[h for v in traces for h in v]
    def summarize(h):
        c=Counter(x["status"] for x in h);n=sum(c[s] for s in ELIGIBLE)
        return dict(eligible=n,roots=c["root"],suffix=c["suffix"],delegated=c["delegate"],
                    capped=c["cap"],unsafe=c["unsafe"],option_limit=c["option_limit"],no_reference=c["no_reference"],
                    root_rate=c["root"]/n if n else None,evaluated_rate=(c["root"]+c["suffix"])/n if n else None)
    out=summarize(hs)
    out["eligible_turns"]=sum(len({h["turn"] for h in v if h["status"] in ELIGIBLE}) for v in traces)
    out["searched_turns"]=sum(len({h["turn"] for h in v if h["status"]=="root"}) for v in traces)
    out["turn_rate"]=out["searched_turns"]/out["eligible_turns"] if out["eligible_turns"] else None
    out["by_kind"]={k:summarize([h for h in hs if h["kind"]==k]) for k in KINDS}
    out["games_capped"]=sum(any(h["status"]=="cap" for h in v) for v in traces)
    return out

def quality(rows,choose=lambda i,a:True):
    gs=[]
    for r in rows:
        g=[]
        for i,a in enumerate(r["anchors"]):
            if not choose(i,a):continue
            m=metric(a);c=carry_metric(a)
            g.append(dict(**m,carry_delta=c["delta"],carry_critical_better=c["critical_better"],carry_critical_worse=c["critical_worse"]))
        if g:gs.append(g)
    if not gs:return dict(states=0,games=0,delta=None,ci95=None,carry_delta=None,carry_ci95=None)
    samples=[x for g in gs for x in g];avg=lambda k:[mean(x[k] for x in g) for g in gs]
    counts=("critical_better","critical_worse","different_root","suffix_changes","carry_critical_better","carry_critical_worse")
    return dict(states=len(samples),games=len(gs),ci95=ci(avg("delta")),carry_ci95=ci(avg("carry_delta")),
        **{k:sum(x[k] for x in samples) if k in counts else mean(avg(k)) for k in samples[0]})

def stats(rows):
    for r in rows:validate(r)
    actual=[SCORE[r["expanded"]["outcome"]]-SCORE[r["four"]["outcome"]] for r in rows]
    return dict(games=len(rows),expanded=coverage(rows,"hooks"),four=coverage(rows,"four_hooks"),
        all_roots=quality(rows),later=quality(rows,lambda i,a:i>0),
        after_four=quality(rows,lambda i,a:i>=CAP),same_turn=quality(rows,lambda i,a:a["same_turn"]),
        by_kind={k:quality(rows,lambda i,a:i>0 and a["kind"]==k) for k in KINDS},
        same_actual_result=quality([r for r in rows if r["expanded"]["outcome"]==r["four"]["outcome"]],lambda i,a:i>0),
        wins={k:sum(r[k]["outcome"]=="left" for r in rows) for k in ("expanded","four")},
        actual_delta=mean(actual),actual_ci95=ci(actual),
        simulations=sum(r["simulations"]+r["control_rollouts"]+r["four_rollouts"] for r in rows),
        runtime_expanded=sum(1+sum(len(a["legal"])*ROLLOUTS_PER_ACTION for a in r["anchors"]) for r in rows),runtime_four=sum(r["four_rollouts"] for r in rows),
        elapsed_mean=mean(r["seconds"] for r in rows),elapsed_max=max(r["seconds"] for r in rows))

def gate(q,cohorts):
    L=q["later"];S=q["same_turn"];A=q["after_four"];types=q["by_kind"]
    cover=q["expanded"];base=q["four"]
    harm=bool(q["actual_ci95"] and q["actual_ci95"][1]<0) or any(v["states"]>=20 and v["ci95"] and v["ci95"][1]<0 for v in [S,A,*types.values()])
    signal=bool(L["states"]>=200 and L["games"]>=80 and L["delta"]>=.005 and L["ci95"] and L["ci95"][0]>0 and
        L["carry_ci95"] and L["carry_ci95"][0]>0 and A["states"]>=50 and S["states"]>=50 and
        all(types[k]["states"]>=20 for k in TACTICAL) and cover["turn_rate"]>base["turn_rate"] and
        cover["evaluated_rate"]>base["evaluated_rate"] and all(v["later"]["delta"] is not None and v["later"]["delta"]>=0 for v in cohorts.values()))
    return dict(signal=signal,harm=harm,verdict="REPLICATE_EXPANDED_COVERAGE" if signal and not harm else "NO_GO_OR_INCONCLUSIVE",promoted=False)

def report():
    assert_frozen();rows=[];by=[[],[]];panel=train=None
    for w in range(WORKERS):
        d=json.loads(Path(f"expanded414-{w}.json").read_text())
        if (d["main_sha"]!=MAIN_SHA or d["reference"]!=NEURAL195_SHA or d["rule_sha"]!=FROZEN_HASH
            or [len(set(p)) for p in d["panels"]]!=[40,12] or len(set(d["train"]))!=96
            or set(d["panels"][0])&set(d["panels"][1]) or set(sum(d["panels"],[]))&set(d["train"])
            or (w and (d["panels"]!=panel or d["train"]!=train))):raise ValueError("Provenance")
        panel,train=d["panels"],d["train"];schedule=[list(t) for t in jobs(w)]
        if [r["schedule"] for r in d["rows"]]!=schedule or [r["seed"] for r in d["rows"]]!=[t[4] for t in schedule]:raise ValueError("Schedule")
        for r in d["rows"]:by[r["schedule"][0]].append(r)
        rows.extend(d["rows"])
    overall=stats(rows);cohorts={k:stats(v) for k,v in zip(("prior_panel","disjoint_panel"),by)}
    out=dict(overall=overall,cohorts=cohorts,**gate(overall,cohorts),games=N,seed_start=START,
        simulations=overall["simulations"],max_simulations=MAX_BUDGET,max_roots=EXPANDED_CAP,
        rollouts_per_action=ROLLOUTS_PER_ACTION,main_sha=MAIN_SHA,reference=NEURAL195_SHA,api_calls=0,fit_on_replication=False,
        limitations=["Actual trajectories differ; coverage denominators are trajectory-conditional.",
          "One general and one of each tactical kind per own turn; at most 16 roots, safe hooks with at most eight alternatives only.",
          "Same-state matched rollout budget, but larger full-game budget than four-root reference.",
          "Independent sampled confirmation estimates; not exact optimal win probabilities.",
          "First exploratory expansion, no promotion."])
    if out["simulations"]>MAX_BUDGET:raise ValueError("Budget")
    Path("metrics414.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT414",json.dumps(out,allow_nan=False))
if __name__=="__main__":report()
