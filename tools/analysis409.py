"""Integration parity against frozen 404 output (not another strength benchmark)."""
import json
from collections import Counter
from pathlib import Path
from statistics import mean
from tools.analysis404 import jobs as old_jobs,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH,assert_frozen,panels
from tools.rolling399 import CAP,CONFIRM
from tools.teacher350 import KINDS,MAX_OPTIONS
from ismcts_rolling_trial import MAX_ROLLING_ROLLOUTS,ROLLOUTS_PER_ACTION
WORKERS=8
N=64
SOURCE=(0,1,10,11,20,21,30,31)

def source_worker(w):
    if not 0<=w<WORKERS:raise ValueError("Worker")
    return SOURCE[w]

def jobs(w):
    return old_jobs(source_worker(w))

def validate_source(source,panel,learn,w):
    """Compare ordered identities after normalizing the serialized container."""
    expected_panels=[list(p) for p in panel]
    if (source["reference"]!=NEURAL195_SHA or source["main_sha"]!=MAIN_SHA or
        source["rule_sha"]!=FROZEN_HASH or source["panels"]!=expected_panels or source["train"]!=list(learn)):
        raise ValueError("Benchmark provenance")
    schedule=[list(t) for t in jobs(w)]
    if ([r["schedule"] for r in source["rows"]]!=schedule or
        [r["seed"] for r in source["rows"]]!=[t[4] for t in schedule]):
        raise ValueError("Benchmark schedule")
    return {r["seed"]:r for r in source["rows"]}

def report():
    assert_frozen();rows=[];panel=train=None
    for w in range(WORKERS):
        d=json.loads(Path(f"trial409-{w}.json").read_text())
        if (d["main_sha"]!=MAIN_SHA or d["reference"]!=NEURAL195_SHA or d["rule_sha"]!=FROZEN_HASH
            or [len(set(p)) for p in d["panels"]]!=[40,12] or len(set(d["train"]))!=96
            or set(d["panels"][0])&set(d["panels"][1]) or set(sum(d["panels"],[]))&set(d["train"])
            or (w and (d["panels"]!=panel or d["train"]!=train))):raise ValueError("Provenance")
        panel,train=d["panels"],d["train"]
        if [r["schedule"] for r in d["rows"]]!=[list(t) for t in jobs(w)]:raise ValueError("Schedule")
        rows.extend(d["rows"])
    for r in rows:
        n=r["roots"]
        if (not r["parity"] or not 0<=n<=CAP or len(r["options"])!=n or len(r["kinds"])!=n
            or not all(k in KINDS for k in r["kinds"]) or not all(2<=x<=MAX_OPTIONS for x in r["options"])
            or r["trial_rollouts"]!=1+sum(r["options"])*ROLLOUTS_PER_ACTION
            or r["trial_rollouts"]>MAX_ROLLING_ROLLOUTS
            or r["audited_rollouts"]!=r["trial_rollouts"]+n*3*CONFIRM
            or not 0<=r["suffix_changes"]<=2*n or r["seconds"]<0):raise ValueError("Invalid trial")
    multi=sum(r["roots"]>=2 for r in rows)
    if len(rows)!=N or multi<40:raise ValueError("Insufficient multi-root coverage")
    out=dict(verdict="ROLLING_OPT_IN_PARITY_PASSED",games=N,exact_parity=sum(r["parity"] for r in rows),
        multi_root_games=multi,total_roots=sum(r["roots"] for r in rows),root_counts=dict(Counter(r["roots"] for r in rows)),
        by_kind=dict(Counter(k for r in rows for k in r["kinds"])),
        trial_rollouts=sum(r["trial_rollouts"] for r in rows),audited_rollouts=sum(r["audited_rollouts"] for r in rows),
        seconds_mean=mean(r["seconds"] for r in rows),seconds_max=max(r["seconds"] for r in rows),
        suffix_changes=sum(r["suffix_changes"] for r in rows),enabled_by_default=False,promoted=False,
        model=NEURAL195_SHA,main_sha=MAIN_SHA,comparison_run=52676668163,
        limitations=["Identical benchmark seeds for parity only", "One root per eligible own turn, up to four",
            "No browser verification or production deployment"])
    Path("metrics409.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT409",json.dumps(out,allow_nan=False))
if __name__=="__main__":report()
