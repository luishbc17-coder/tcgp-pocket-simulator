"""Store independent progression examples, without mixing older targets."""
from pathlib import Path
import json
import sys
from tools.memory305 import manifest_at,write_manifest,add,verified
from tools.append310 import load_turn_memory
from tools.archive325 import load_resource
from tools.archive330 import load_tactical
from tools.analysis345 import (START,N,WORKERS,CAP,SCHEMA,MEMORY_SHA,FROZEN_HASH,MAIN_SHA,
    NEURAL195_SHA,validate,jobs,assert_frozen)


def load_intermediate(root):
    m=manifest_at(root);files={x["path"]:x for x in m["files"]};seen=set();fit=[];dev=[]
    for run in m.get("intermediate_value_runs",[]):
        if run["schema"]!=SCHEMA or run["reference"]!=NEURAL195_SHA or run["rule_sha"]!=FROZEN_HASH:
            raise ValueError("Intermediate schema mismatch")
        n=0
        for rel in run["files"]:
            i=files[rel]
            if i["role"]!="train_intermediate_value" or not rel.startswith("training/intermediate-value-v1/") or i["source_run"]!=run["run"]:
                raise ValueError("Non-training intermediate source")
            d=json.loads(verified(root,i))
            if d["train"]!=m["paired_roster"] or d["reference"]!=NEURAL195_SHA:
                raise ValueError("Intermediate roster mismatch")
            for r in d["rows"]:
                s=r["seed"]
                if s in seen or not run["seed_start"]<=s<run["seed_stop"] or any(a<=s<b for a,b in m["reserved_ranges"]):
                    raise ValueError("Duplicate or reserved intermediate state")
                validate(r);seen.add(s);n+=1
                (dev if s%5==0 else fit).append(r)
        if n!=run["states"]:raise ValueError("Intermediate count mismatch")
    return fit,dev


def archive(root,source,run):
    assert_frozen()
    m=manifest_at(root);runs=m.setdefault("intermediate_value_runs",[])
    report=json.loads((source/"metrics345.json").read_text())
    expected=dict(reference=NEURAL195_SHA,memory_sha=MEMORY_SHA,rule_sha=FROZEN_HASH,main_sha=MAIN_SHA,train=m["paired_roster"])
    if any(report[k]!=v for k,v in expected.items()) or report["schema"]!=SCHEMA or report["promoted"] is not False or report["holdout_fit"] is not False:
        raise ValueError("Wrong intermediate study")
    if any(x["run"]==run or max(x["seed_start"],START)<min(x["seed_stop"],START+N) for x in runs):
        raise ValueError("Duplicate intermediate source")
    if any(max(a,START)<min(b,START+N) for a,b in m["reserved_ranges"]) or any(max(x["seed_start"],START)<min(x["seed_stop"],START+N) for x in m["paired_runs"]):
        raise ValueError("Training overlaps existing ranges")
    for loader in (load_turn_memory,load_resource,load_tactical,load_intermediate):
        a,b=loader(root)
        if any(START<=r["seed"]<START+N for r in a+b):raise ValueError("Training seed overlap")
    if not any(x.get("stage")==340 for x in m.get("evaluation_runs",[])):raise ValueError("Missing transfer baseline")
    neural=report["neural_train"];learn=m["paired_roster"]
    if len(set(neural))!=64 or not set(neural)<=set(learn):raise ValueError("Neural train roster mismatch")
    records=[];rows=[];seen=set()
    for w in range(WORKERS):
        p=source/f"stage-{w}.json";d=json.loads(p.read_text())
        if (any(d[k]!=v for k,v in expected.items()) or d["neural_train"]!=neural or d["equivalence"]!=12
            or len(d["rows"])!=min(CAP,d["eligible"])):
            raise ValueError("Invalid source shard")
        seeds={s for *_,ss in jobs(w) for s in ss}
        for r in d["rows"]:
            s=r["seed"]
            if s not in seeds or s in seen:raise ValueError("Invalid state seed")
            validate(r);seen.add(s);rows.append(r)
        records.append(p)
    fit=sum(r["seed"]%5!=0 for r in rows);dev=len(rows)-fit
    if len(rows)!=report["states"] or fit!=report["fit_states"] or dev!=report["development_states"]:
        raise ValueError("Wrong sample partition")
    paths=[]
    for w,p in enumerate(records):
        x=add(root,m,p,f"training/intermediate-value-v1/{run}/part-{w:03d}.json.gz","train_intermediate_value",345,
            run=run,compress=True,artifact_name=f"stage345-{w}");paths.append(x["path"])
    add(root,m,source/"metrics345.json",f"diagnostics/345/{run}/metrics345.json.gz","diagnostic_only",345,
        run=run,compress=True,artifact_name="metrics345")
    runs.append(dict(run=run,stage=345,schema=SCHEMA,reference=NEURAL195_SHA,rule_sha=FROZEN_HASH,
        seed_start=START,seed_stop=START+N,states=len(rows),files=paths,partition_rule="seed % 5 == 0 development only"))
    write_manifest(root,m);a,b=load_intermediate(root)
    print("STAGE345_ARCHIVE",json.dumps(dict(run=run,states=len(rows),fit=len(a),development=len(b))))

if __name__=="__main__":archive(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]))
