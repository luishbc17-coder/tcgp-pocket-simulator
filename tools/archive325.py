"""Persist new training schema and experimental candidate, never mix labels."""
from pathlib import Path
import hashlib
import json
import sys
from tools.memory305 import manifest_at,write_manifest,add,verified
from tools.append310 import load_turn_memory
from tools.analysis325 import (SCHEMA,START,N,REFERENCE,MEMORY_SHA,FROZEN_HASH,WORKERS,
    MAX_STATES,validate,jobs,assert_frozen,fit,GATE,RIDGE,MIN_COUNT)


def load_resource(root):
    m=manifest_at(root);by_path={x["path"]:x for x in m["files"]}
    seen=set();fitrows=[];dev=[]
    for run in m.get("resource_value_runs",[]):
        if run["schema"]!=SCHEMA or run["reference"]!=REFERENCE or run["rule_sha"]!=FROZEN_HASH:
            raise ValueError("Wrong resource schema")
        count=0
        for rel in run["files"]:
            i=by_path[rel]
            if (i["role"]!="train_resource_value" or not rel.startswith("training/resource-value-v1/")
                or i["source_run"]!=run["run"]):raise ValueError("Non-training resource source")
            d=json.loads(verified(root,i))
            if d["train"]!=m["paired_roster"] or d["reference"]!=REFERENCE:raise ValueError("Invalid train roster")
            for r in d["rows"]:
                s=r["seed"]
                if (s in seen or not run["seed_start"]<=s<run["seed_stop"]
                    or any(a<=s<b for a,b in m["reserved_ranges"])):
                    raise ValueError("Duplicate or reserved resource state")
                seen.add(s);count+=1;validate(r)
                (dev if s%5==0 else fitrows).append(r)
        if count!=run["states"]:raise ValueError("Resource count mismatch")
    return fitrows,dev


def archive(root,source,run):
    assert_frozen()
    m=manifest_at(root);runs=m.setdefault("resource_value_runs",[])
    report=json.loads((source/"metrics325.json").read_text())
    cand=source/"candidate325.json";candidate=json.loads(cand.read_text())
    if (report["schema"]!=SCHEMA or report["reference"]!=REFERENCE or report["memory_sha"]!=MEMORY_SHA
        or report["rule_sha"]!=FROZEN_HASH or report["train"]!=m["paired_roster"]
        or report["promoted"] is not False or report["holdout_fit"] is not False
        or report["candidate_sha"]!=hashlib.sha256(cand.read_bytes()).hexdigest()
        or candidate["schema"]!=SCHEMA or candidate["reference"]!=REFERENCE or candidate["rule_sha"]!=FROZEN_HASH
        or candidate["memory_sha"]!=MEMORY_SHA or candidate["train"]!=m["paired_roster"]
        or candidate["promoted"] is not False or candidate["gate"]!=GATE or candidate["ridge"]!=RIDGE
        or candidate["min_count"]!=MIN_COUNT):
        raise ValueError("Incompatible resource report or model")
    if any(x["run"]==run or max(x["seed_start"],START)<min(x["seed_stop"],START+N) for x in runs):
        raise ValueError("Resource run already used")
    if any(max(a,START)<min(b,START+N) for a,b in m["reserved_ranges"]):
        raise ValueError("Training overlaps holdout")
    if any(max(x["seed_start"],START)<min(x["seed_stop"],START+N) for x in m["paired_runs"]):
        raise ValueError("Training overlaps paired seeds")
    a,b=load_turn_memory(root);a1,b1=load_resource(root)
    if any(START<=r["seed"]<START+N for r in a+b+a1+b1):raise ValueError("Existing seed overlap")
    if not any(x.get("stage")==320 for x in m.get("evaluation_runs",[])):raise ValueError("Missing validated baseline")
    records=[];rows=[];seen=set()
    for w in range(WORKERS):
        p=source/f"resource-{w}.json";d=json.loads(p.read_text())
        if (d["reference"]!=REFERENCE or d["rule_sha"]!=FROZEN_HASH or d["memory_sha"]!=MEMORY_SHA
            or d["train"]!=m["paired_roster"] or len(d["rows"])!=min(MAX_STATES,d["eligible"])):
            raise ValueError("Invalid training shard")
        seeds={s for *_,ss in jobs(w) for s in ss}
        for r in d["rows"]:
            s=r["seed"]
            if s not in seeds or s in seen:raise ValueError("Invalid training seed")
            seen.add(s);validate(r);rows.append(r)
        records.append(p)
    fitrows=[r for r in rows if r["seed"]%5!=0];dev=[r for r in rows if r["seed"]%5==0]
    if (len(rows)!=report["states"] or len(fitrows)!=report["fit_states"] or len(dev)!=report["development_states"]
        or candidate["fit_states"]!=len(fitrows)):
        raise ValueError("Training partition mismatch")
    # Refit deterministically to confirm no holdout or development influence.
    import numpy as np
    expected=fit(fitrows)
    if set(expected)!=set(candidate["weights"]):raise ValueError("Model action mismatch")
    for k,v in expected.items():
        actual=candidate["weights"][k]
        if actual["n"]!=v["n"] or not np.allclose(actual["weights"],v["weights"],rtol=1e-10,atol=1e-10):
            raise ValueError("Candidate not derived from fit partition")
    paths=[]
    for w,p in enumerate(records):
        x=add(root,m,p,f"training/resource-value-v1/{run}/part-{w:03d}.json.gz","train_resource_value",325,
              run=run,compress=True,artifact_name=f"resource325-{w}")
        paths.append(x["path"])
    add(root,m,source/"metrics325.json",f"diagnostics/325/{run}/metrics325.json.gz","diagnostic_only",325,
        run=run,compress=True,artifact_name="metrics325")
    add(root,m,cand,"models/candidate325.json","checkpoint",325,run=run,artifact_name="metrics325")
    runs.append(dict(run=run,stage=325,schema=SCHEMA,reference=REFERENCE,rule_sha=FROZEN_HASH,
        seed_start=START,seed_stop=START+N,states=len(rows),files=paths,partition_rule="seed % 5 == 0 development only"))
    write_manifest(root,m);fitrows,dev=load_resource(root)
    print("RESOURCE325_ARCHIVE",json.dumps(dict(run=run,states=len(rows),fit=len(fitrows),development=len(dev))))

if __name__=="__main__":archive(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]))
