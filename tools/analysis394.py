"""Strict parity gate for the manually activated integration candidate."""
import json
from collections import Counter
from pathlib import Path
from statistics import mean
from tools.analysis389 import jobs as schedule389,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH,assert_frozen,panels
from ismcts_trial import MAX_ROLLOUTS,ROLLOUTS_PER_ACTION

WORKERS=4
N=64
START=693_000_000

def jobs(w):
    if not 0<=w<WORKERS:raise ValueError("Worker")
    for p,o,i,j,s,k in schedule389(w):yield p,o,i,j,s+12_000_000,k

def report():
    assert_frozen();rows=[];panel=train=None
    for w in range(WORKERS):
        d=json.loads(Path(f"trial394-{w}.json").read_text())
        if (d["main_sha"]!=MAIN_SHA or d["reference"]!=NEURAL195_SHA or d["rule_sha"]!=FROZEN_HASH
            or [len(set(p)) for p in d["panels"]]!=[40,12] or len(set(d["train"]))!=96
            or set(d["panels"][0])&set(d["panels"][1]) or set(sum(d["panels"],[]))&set(d["train"])
            or (w and (d["panels"]!=panel or d["train"]!=train))):raise ValueError("Provenance")
        panel,train=d["panels"],d["train"]
        if [r["schedule"] for r in d["rows"]]!=[list(t) for t in jobs(w)]:raise ValueError("Schedule")
        rows.extend(d["rows"])
    for r in rows:
        if not r["parity"] or not 1<=r["trial_rollouts"]<=MAX_ROLLOUTS or r["seconds"]<0:raise ValueError("Invalid trial")
        if r["eligible"] and r["trial_rollouts"]!=2+r["options"]*ROLLOUTS_PER_ACTION:raise ValueError("Trial budget")
        if not r["eligible"] and r["trial_rollouts"]!=1:raise ValueError("No anchor budget")
    eligible=[r for r in rows if r["eligible"]]
    if len(rows)!=N or len(eligible)<40:raise ValueError("Insufficient parity coverage")
    out=dict(verdict="OPT_IN_PARITY_PASSED",games=N,eligible=len(eligible),exact_parity=sum(r["parity"] for r in rows),
        trial_rollouts=sum(r["trial_rollouts"] for r in rows),oracle_rollouts=sum(r["oracle_rollouts"] for r in rows),
        trial_seconds_mean=mean(r["seconds"] for r in rows),trial_seconds_max=max(r["seconds"] for r in rows),
        by_kind=dict(Counter(r["kind"] for r in eligible)),changed_roots=sum(r["changed_root"] for r in eligible),
        suffix_changes=sum(r["suffix_changes"] for r in eligible),model=NEURAL195_SHA,main_sha=MAIN_SHA,
        enabled_by_default=False,promoted=False,ui_interactively_verified=False)
    Path("metrics394.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT394",json.dumps(out,allow_nan=False))
if __name__=="__main__":report()
