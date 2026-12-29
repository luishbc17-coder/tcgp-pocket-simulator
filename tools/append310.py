"""Append multi-world training states to the permanent data branch, no schema mixing."""
from pathlib import Path
import json
import sys
from tools.memory305 import manifest_at,write_manifest,add,verified
from tools.analysis310 import validate_state,jobs,REFERENCE,MEMORY_SHA,WORKERS,MAX_STATES

SCHEMA="multiworld-draw-support-v1"

def load_turn_memory(root):
    m=manifest_at(root)
    by_path={x["path"]:x for x in m["files"]}
    seen=set()
    fit=[];dev=[]
    for run in m.get("turn_value_runs",[]):
        if run["schema"]!=SCHEMA or run["reference"]!=REFERENCE:raise ValueError("Incompatible multiworld schema")
        count=0
        for rel in run["files"]:
            i=by_path[rel]
            if i["role"]!="train_turn_value" or not rel.startswith("training/turn-value-v1/") or i["source_run"]!=run["run"]:
                raise ValueError("Non-training source in turn loader")
            d=json.loads(verified(root,i))
            if d["train"]!=m["paired_roster"] or d["reference"]!=REFERENCE:raise ValueError("Turn roster mismatch")
            for r in d["rows"]:
                seed=r["seed"]
                if seed in seen or any(a<=seed<b for a,b in m["reserved_ranges"]):
                    raise ValueError("Duplicate or reserved turn sample")
                seen.add(seed);count+=1;validate_state(r)
                (dev if seed%5==0 else fit).append(r)
        if count!=run["states"]:raise ValueError("Turn count mismatch")
    return fit,dev


def append(root,source,run,report_run=None):
    m=manifest_at(root)
    runs=m.setdefault("turn_value_runs",[])
    if any(x["run"]==run for x in runs):raise ValueError("Duplicate turn source")
    report=json.loads((source/"metrics310.json").read_text())
    if report["reference"]!=REFERENCE or report["memory_sha"]!=MEMORY_SHA or report["train"]!=m["paired_roster"] or report["promoted"] or report["holdout_fit"]:
        raise ValueError("Incompatible or unverified turn study")
    records=[];seen=set();state_count=0
    existing_fit,existing_dev=load_turn_memory(root)
    prior_seeds={r["seed"] for r in existing_fit+existing_dev}
    for w in range(WORKERS):
        p=source/f"turn-{w}.json";d=json.loads(p.read_text())
        if (d["reference"]!=REFERENCE or d["memory_sha"]!=MEMORY_SHA or d["train"]!=m["paired_roster"]
            or len(d["rows"])!=min(MAX_STATES,d["eligible_games"])):
            raise ValueError("Invalid source shard")
        seeds={s for _,_,_,ss in jobs(w) for s in ss}
        for r in d["rows"]:
            s=r["seed"]
            if s not in seeds or s in seen or s in prior_seeds or any(a<=s<b for a,b in m["reserved_ranges"]):
                raise ValueError("Ineligible turn sample")
            validate_state(r);seen.add(s);state_count+=1
        records.append((w,p))
    if state_count!=report["compared_states"]:raise ValueError("Report state count differs")
    files=[]
    for w,p in records:
        item=add(root,m,p,f"training/turn-value-v1/{run}/part-{w:03d}.json.gz","train_turn_value",310,
                 run=run,compress=True,artifact_name=f"turn310-{w}")
        files.append(item["path"])
    add(root,m,source/"metrics310.json",f"diagnostics/310/{run}/metrics310.json.gz",
        "diagnostic_only",310,run=report_run or run,compress=True,artifact_name="metrics310")
    runs.append(dict(run=run,report_run=report_run or run,stage=310,schema=SCHEMA,reference=REFERENCE,states=state_count,
                     world_count=report["continuations"],files=files,partition_rule="seed % 5 == 0 development only"))
    write_manifest(root,m)
    fit,dev=load_turn_memory(root)
    print("TURN_MEMORY310",json.dumps(dict(states=state_count,fit=len(fit),development=len(dev),run=run)))

if __name__=="__main__":
    append(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]),int(sys.argv[4]) if len(sys.argv)>4 else None)
