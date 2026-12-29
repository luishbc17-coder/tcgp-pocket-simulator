"""Persist evaluation-only evidence, keeping these seeds out of fitting."""
from pathlib import Path
import json
import sys
from tools.memory305 import manifest_at,write_manifest,add
from tools.append310 import load_turn_memory
from tools.analysis320 import (START,N,REFERENCE,MEMORY_SHA,FROZEN_HASH,
    WORKERS,valid_row,jobs,AUDIT_CAP,assert_frozen)
from tools.analysis310 import validate_state


def archive(root,source,run):
    assert_frozen()
    m=manifest_at(root);runs=m.setdefault("evaluation_runs",[])
    report=json.loads((source/"metrics320.json").read_text())
    if (report["reference"]!=REFERENCE or report["memory_sha"]!=MEMORY_SHA or report["rule_sha"]!=FROZEN_HASH
        or report["train"]!=m["paired_roster"] or report["paired_games"]!=N
        or report["fit_on_validation"] is not False or report["promoted"] is not False):
        raise ValueError("Invalid reserved report")
    if any(x["run"]==run for x in runs):raise ValueError("Duplicate evaluation source")
    if any(max(a,START)<min(b,START+N) for a,b in m["reserved_ranges"]):
        raise ValueError("Existing reserved range overlap")
    if any(max(x["seed_start"],START)<min(x["seed_stop"],START+N) for x in m["paired_runs"]):
        raise ValueError("Evaluation overlaps paired training")
    fit,dev=load_turn_memory(root)
    if not any(x["stage"]==310 for x in m.get("turn_value_runs",[])):
        raise ValueError("Missing persistent turn memory")
    if any(START<=r["seed"]<START+N for r in fit+dev):
        raise ValueError("Evaluation overlaps turn training")
    panels=report["rosters"];learn=m["paired_roster"]
    if (len(panels)!=2 or any(len(p)!=30 or len(set(p))!=30 for p in panels)
        or set(panels[0])&set(panels[1]) or set(learn)&set(panels[0]+panels[1])):
        raise ValueError("Evaluation roster contamination")
    valid=[];states=0
    if not any(x.get("stage")==315 for x in runs):raise ValueError("Missing 315 validation evidence")
    for x in runs:
        if set(panels[0]+panels[1])&{k for panel in x.get("rosters",[]) for k in panel}:
            raise ValueError("Previously reserved evaluation roster overlap")
    for w in range(WORKERS):
        p=source/f"repeat-{w}.json";d=json.loads(p.read_text())
        if (d["reference"]!=REFERENCE or d["memory_sha"]!=MEMORY_SHA or d["rule_sha"]!=FROZEN_HASH
            or d["rosters"]!=panels or d["train"]!=learn
            or [r["seed"] for r in d["rows"]]!=[s for *_,ss in jobs(w) for s in ss]):
            raise ValueError("Invalid reserved shard")
        for r in d["rows"]:valid_row(r)
        eligible={r["seed"]:r for r in d["rows"] if len(r["actions"])>1}
        if len(d["audit"])!=min(AUDIT_CAP,len(eligible)) or len({r["seed"] for r in d["audit"]})!=len(d["audit"]):
            raise ValueError("Incomplete audit")
        for r in d["audit"]:
            validate_state(r)
            game=eligible[r["seed"]];t=r["context"]["turn"]
            if t not in game["turns"][1:] or game["actions"][game["turns"].index(t)]!=r["context"]["heuristic"]:
                raise ValueError("Wrong later audit action")
        states+=len(eligible);valid.append(p)
    if states!=report["results"]["all"]["repeated_games"]:raise ValueError("Intervention count mismatch")
    paths=[]
    for w,p in enumerate(valid):
        item=add(root,m,p,f"evaluation/320/{run}/{p.name}.gz","evaluation_only",320,run=run,
                 compress=True,artifact_name=f"repeat320-{w}")
        paths.append(item["path"])
    item=add(root,m,source/"metrics320.json",f"evaluation/320/{run}/metrics320.json.gz",
             "evaluation_only",320,run=run,compress=True,artifact_name="metrics320")
    m["reserved_ranges"].append([START,START+N])
    runs.append(dict(run=run,stage=320,reference=REFERENCE,rule_sha=FROZEN_HASH,seed_start=START,
                     seed_stop=START+N,paired_games=N,rosters=panels,files=paths+[item["path"]],
                     role="evaluation_only",fit_on_validation=False))
    write_manifest(root,m)
    print("RESERVED320_ARCHIVE",json.dumps(dict(run=run,paired_games=N,states=states,role="evaluation_only")))

if __name__=="__main__":archive(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]))
