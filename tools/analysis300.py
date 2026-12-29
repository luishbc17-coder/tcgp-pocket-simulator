"""Pre-registered development and reserved evaluation schedules, no promotion."""
from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import json
import math
from tools.analysis295 import jobs as old_jobs, N as TRAIN_N, SCORE, CAPS
from tools.analysis290 import pairs, roster, summarize
from tools.teach300 import TRAINABLE, VERSION, THRESHOLD, fit, estimate, expand

TRAIN_START=472_000_000
SHIFT=10_000_000
VAL_START=482_000_000
WORKERS=20
VAL_GROUPS=15
VAL_SIZE=40
VAL_N=WORKERS*VAL_GROUPS*VAL_SIZE
OPPONENTS=("strategic","planning")
REFERENCE="f296ee10c23b143586a138e75fb0dcdacc8875b76daab226b3f7dc3c4d2b1707"


def train_jobs(worker):
    for opp,i,j,ss in old_jobs(worker):
        yield opp,i,j,range(ss.start+SHIFT,ss.stop+SHIFT)


def val_jobs(worker):
    if not 0<=worker<WORKERS:raise ValueError("Invalid worker")
    cohort,part=divmod(worker,5)
    panel,opp=divmod(cohort,2)
    schedule=pairs(panel)
    # Use a deterministic subset of 75 cross/mirror matchups per cohort.
    for k in range(VAL_GROUPS):
        i,j=schedule[part*VAL_GROUPS+k]
        g=worker*VAL_GROUPS+k
        yield panel,opp,i,j,range(VAL_START+g*VAL_SIZE,VAL_START+(g+1)*VAL_SIZE)


def read_training():
    rows=[]
    rosters=None
    for w in range(WORKERS):
        d=json.loads(Path(f"teach-{w}.json").read_text())
        if d["reference"]!=REFERENCE or len(d["train"])!=96 or len(set(d["train"]))!=96 or (w and d["train"]!=rosters):
            raise ValueError("Training reference/roster mismatch")
        rosters=d["train"]
        expected=[s for _,_,_,ss in train_jobs(w) for s in ss]
        if [r["seed"] for r in d["rows"]]!=expected:
            raise ValueError("Incomplete training shard")
        rows+=d["rows"]
    if len(rows)!=TRAIN_N:raise ValueError("Training count mismatch")
    return rows,rosters


def observations(rows):
    """Every outcome is collected. No winner/loser selection of examples."""
    fitrows=defaultdict(list)
    checkrows=defaultdict(list)
    metrics=defaultdict(Counter)
    for r in rows:
        if r["baseline"] not in SCORE or set(r["events"])-set((*TRAINABLE,"evolution")):
            raise ValueError("Invalid training outcome")
        base=SCORE[r["baseline"]]
        for kind,rec in r["events"].items():
            e=rec["event"]
            planned=[t["choice"] for t in rec["tests"]]
            legal=e["legal"]
            if (e["kind"]!=kind or e["selected"] not in legal or len(set(legal))!=len(legal)
                or len(planned)!=min(CAPS[kind],len(legal)-1) or not planned
                or len(set(planned))!=len(planned) or any(x not in legal or x==e["selected"] for x in planned)
                or rec["eligible_calls"]<1):
                raise ValueError("Incomplete counterfactual observations")
            metrics[kind]["checkpoints"]+=1
            for t in rec["tests"]:
                if t["outcome"] not in SCORE:raise ValueError("Invalid result")
                y=SCORE[t["outcome"]]-base
                metrics[kind]["alternatives"]+=1
                metrics[kind]["better" if y>0 else "worse" if y<0 else "equal"]+=1
                if kind in TRAINABLE:
                    expand(t["x"])
                    (checkrows if r["seed"]%5==0 else fitrows)[kind].append((t["x"],y))
    return fitrows,checkrows,metrics


def train():
    rows,train_roster=read_training()
    fitrows,checkrows,metrics=observations(rows)
    count=sum(r["plain_check"] for r in rows)
    if count!=240 or not metrics["evolution"]["checkpoints"]:
        raise ValueError("Missing equivalence checks or planned evolution capture")
    models={k:fit(fitrows[k]) for k in TRAINABLE}
    diagnostics={}
    for kind,model in models.items():
        checks=checkrows[kind]
        if not checks:raise ValueError("Missing development check")
        vals=[(estimate(model,x),y) for x,y in checks]
        chosen=[y for v,y in vals if v>THRESHOLD]
        diagnostics[kind]=dict(fit_examples=len(fitrows[kind]),dev_check_examples=len(vals),
            mse=sum((v-y)**2 for v,y in vals)/len(vals),
            zero_predictor_mse=sum(y*y for _,y in vals)/len(vals),
            threshold_examples=len(chosen),threshold_mean_delta=sum(chosen)/len(chosen) if chosen else None)
    out=dict(version=VERSION,threshold=THRESHOLD,reference=REFERENCE,train=train_roster,
             models=models,diagnostics=diagnostics,training_metrics={k:dict(v) for k,v in metrics.items()},
             training_baseline_games=TRAIN_N,plain_equivalence_checks=count,
             training_simulations=TRAIN_N+count+sum(v["alternatives"] for v in metrics.values()),
             holdout_fit=False,one_intervention=True,promoted=False)
    Path("candidate300.json").write_text(json.dumps(out,allow_nan=False))
    print("TRAIN300",json.dumps({k:v for k,v in out.items() if k not in ("models","train")}))


def report():
    raw=Path("candidate300.json").read_bytes()
    model=json.loads(raw)
    sig=hashlib.sha256(raw).hexdigest()
    buckets=defaultdict(list)
    rosters=None
    for w in range(WORKERS):
        d=json.loads(Path(f"teachval-{w}.json").read_text())
        if d["model"]!=sig or d["reference"]!=REFERENCE:
            raise ValueError("Candidate or reference changed")
        panels=d["rosters"]
        if (len(panels)!=2 or any(len(p)!=30 or len(set(p))!=30 for p in panels)
            or set(panels[0])&set(panels[1]) or set(model["train"])&set(panels[0]+panels[1])
            or (w and panels!=rosters)):
            raise ValueError("Reserved roster contamination")
        rosters=panels
        rows=d["rows"]
        if len(rows)!=VAL_GROUPS*VAL_SIZE:raise ValueError("Incomplete evaluation shard")
        for k,(panel,opp,i,j,seeds) in enumerate(val_jobs(w)):
            block=rows[k*VAL_SIZE:(k+1)*VAL_SIZE]
            if [r[0] for r in block]!=list(seeds):raise ValueError("Validation seed mismatch")
            for r in block:
                if (len(r)!=5 or r[1] not in SCORE or r[2] not in SCORE or r[3] not in (0,1)
                    or (r[3]==0 and (r[1]!=r[2] or r[4] is not None))
                    or (r[3]==1 and r[4] not in TRAINABLE)):
                    raise ValueError("Invalid evaluated intervention")
                item=(panel,opp,i,j,r[:4])
                for tag in ("all",f"panel{panel}",OPPONENTS[opp],f"panel{panel}_{OPPONENTS[opp]}",r[4] or "unchanged"):
                    buckets[tag].append(item)
    if len(buckets["all"])!=VAL_N:raise ValueError("Incomplete paired evaluation")
    results={k:summarize(v) for k,v in buckets.items()}
    all_=results["all"]
    cohorts=[results[f"panel{p}_{o}"] for p in range(2) for o in OPPONENTS]
    criteria=dict(positive_interval=bool(all_["ci95_exploratory_pp"] and all_["ci95_exploratory_pp"][0]>0),
        every_cohort_nonnegative=all(c["delta_pp"]>=0 for c in cohorts),
        every_cohort_intervened=all(c["interventions"]>0 for c in cohorts),
        gain_3_relative_pct=bool(all_["relative_pct"] is not None and all_["relative_pct"]>=3),
        gain_3_pp=all_["delta_pp"]>=3)
    out=dict(model_sha=sig,reference=REFERENCE,training=model["training_metrics"],development=model["diagnostics"],
             training_simulations=model["training_simulations"],plain_equivalence_checks=model["plain_equivalence_checks"],
             evaluation_simulations=2*VAL_N,results=results,criteria=criteria,rosters=rosters,
             holdout_fit=False,promoted=False,limitations=["single realized common-RNG continuation per action",
             "one learned override per game; evolution collected only, not acted on",
             "development check split by seed, not deck; reserved evaluation decks disjoint from fit"])
    Path("metrics300.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT300",json.dumps(out,allow_nan=False))


if __name__=="__main__":
    import sys
    {"train":train,"report":report}[sys.argv[1]]()
