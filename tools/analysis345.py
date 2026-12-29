"""Intermediate progression study, training-only, no policy promotion."""
from pathlib import Path
import json
from collections import defaultdict
from tools.analysis295 import jobs as old_jobs
from tools.analysis310 import validate_state,score_state,average
from tools.analysis315 import FROZEN_HASH,assert_frozen
from tools.analysis335 import MAIN_SHA,NEURAL195_SHA
from tools.turn310 import WORLDS,ACTIONS,DELEGATE

START=562_000_000
N=4800
WORKERS=20
CAP=30
MEMORY_SHA="bf0a192a7e2308487713e98303b8908f3fba58a3"
SCHEMA="multiworld-intermediate-support-v1"


def jobs(w):
    for o,i,j,ss in old_jobs(w):yield o,i,j,range(ss.start+100_000_000,ss.stop+100_000_000)


def validate(r):
    validate_state(r)
    goal=r["context"]["goal"]
    if goal["base_stage"]!=0 or goal["target_stage"]!=1 or goal["candy"] is not False:
        raise ValueError("Wrong intermediate progression schema")


def report():
    assert_frozen();learn=None;neural=None;scout=eligible=equivalence=simulations=0;seen=set();rows=[]
    for w in range(WORKERS):
        d=json.loads(Path(f"stage-{w}.json").read_text())
        if (d["reference"]!=NEURAL195_SHA or d["main_sha"]!=MAIN_SHA or d["rule_sha"]!=FROZEN_HASH
            or d["memory_sha"]!=MEMORY_SHA or len(set(d["train"]))!=96 or len(set(d["neural_train"]))!=64
            or not set(d["neural_train"])<=set(d["train"]) or (w and (d["train"]!=learn or d["neural_train"]!=neural))):
            raise ValueError("Reference or training roster mismatch")
        learn,neural=d["train"],d["neural_train"];seeds={s for *_,ss in jobs(w) for s in ss}
        if (d["scout"]!=len(seeds) or d["equivalence"]!=12 or not 0<=d["eligible"]<=len(seeds)
            or len(d["rows"])!=min(CAP,d["eligible"])):
            raise ValueError("Incomplete sample")
        scout+=d["scout"];eligible+=d["eligible"];equivalence+=d["equivalence"]
        for r in d["rows"]:
            if r["seed"] not in seeds or r["seed"] in seen:raise ValueError("Invalid sampled seed")
            validate(r);seen.add(r["seed"]);rows.append(r);simulations+=WORLDS*len(r["context"]["options"])
    if scout!=N or equivalence!=240 or not rows:raise ValueError("Incomplete stage study")
    fit=[r for r in rows if r["seed"]%5!=0];dev=[r for r in rows if r["seed"]%5==0]
    if not fit or not dev:raise ValueError("Missing train/development partition")
    def stats(rr):return average([(r,score_state(r)) for r in rr])
    groups=defaultdict(list)
    for r in dev:
        c=r["context"]
        for k in ("ready_now" if c["goal"]["ready"] else "next_turn",
            "competing_supporters" if len(c["options"])>=3 else "single_option",
            "intervention" if c["heuristic"]!=DELEGATE else "delegated"):groups[k].append(r)
    out=dict(schema=SCHEMA,reference=NEURAL195_SHA,main_sha=MAIN_SHA,rule_sha=FROZEN_HASH,memory_sha=MEMORY_SHA,
        train=learn,neural_train=neural,scout=scout,eligible=eligible,equivalence=equivalence,states=len(rows),
        fit_states=len(fit),development_states=len(dev),continuations=simulations,simulations=scout+equivalence+simulations,
        max_simulations=N+240+WORKERS*CAP*WORLDS*len(ACTIONS),training=stats(fit),development=stats(dev),
        groups={k:stats(v) for k,v in groups.items()},promoted=False,holdout_fit=False,
        limitations=["new intermediate goal only when no stage-2 goal exists; not all progression paths",
            "known own deck composition, not actual remaining order or opponent hidden cards",
            "same frozen probability threshold as 310; no fitting or threshold tuning",
            "real same-turn advancement and acquisition separate from outcome; development not reserved holdout"])
    if out["simulations"]>out["max_simulations"]:raise ValueError("Budget exceeded")
    Path("metrics345.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT345",json.dumps({k:v for k,v in out.items() if k not in ("train","neural_train")},allow_nan=False))

if __name__=="__main__":report()
