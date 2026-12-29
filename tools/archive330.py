"""Store separately typed tactical labels and verified multi-objective candidate."""
from pathlib import Path
import hashlib
import json
import sys
from collections import Counter
import numpy as np
from tools.memory305 import manifest_at,write_manifest,add,verified
from tools.append310 import load_turn_memory
from tools.archive325 import load_resource
from tools.analysis330 import (SCHEMA,START,N,REFERENCE,MEMORY_SHA,FROZEN_HASH,WORKERS,CAP,
    validate,jobs,assert_frozen,fit,RIDGE,MIN_COUNT,SCORE_GATE,POINT_GATE)
from tools.tactics330 import KINDS


def load_tactical(root):
    m=manifest_at(root);by_path={x["path"]:x for x in m["files"]}
    seen=set();train=[];dev=[]
    for run in m.get("tactical_value_runs",[]):
        if run["schema"]!=SCHEMA or run["reference"]!=REFERENCE or run["rule_sha"]!=FROZEN_HASH:
            raise ValueError("Tactical schema mismatch")
        n=0
        for rel in run["files"]:
            i=by_path[rel]
            if (i["role"]!="train_tactical_value" or not rel.startswith("training/tactical-value-v1/")
                or i["source_run"]!=run["run"]):raise ValueError("Non-training tactical source")
            d=json.loads(verified(root,i))
            if d["train"]!=m["paired_roster"] or d["reference"]!=REFERENCE:raise ValueError("Tactical roster mismatch")
            for r in d["rows"]:
                s=r["seed"];k=(s,r["event"]["kind"])
                if k in seen or not run["seed_start"]<=s<run["seed_stop"] or any(a<=s<b for a,b in m["reserved_ranges"]):
                    raise ValueError("Duplicate or reserved tactical state")
                validate(r);seen.add(k);n+=1
                (dev if s%5==0 else train).append(r)
        if n!=run["states"]:raise ValueError("Tactical count mismatch")
    return train,dev


def archive(root,source,run):
    assert_frozen()
    m=manifest_at(root);runs=m.setdefault("tactical_value_runs",[])
    rp=source/"metrics330.json";report=json.loads(rp.read_text())
    cp=source/"candidate330.json";candidate=json.loads(cp.read_text())
    for x in (report,candidate):
        if (x["schema"]!=SCHEMA or x["reference"]!=REFERENCE or x["rule_sha"]!=FROZEN_HASH
            or x["memory_sha"]!=MEMORY_SHA or x["train"]!=m["paired_roster"] or x["promoted"] is not False):
            raise ValueError("Incompatible tactical evidence")
    if (report["holdout_fit"] is not False or report["candidate_sha"]!=hashlib.sha256(cp.read_bytes()).hexdigest()
        or any(candidate[k]!=v for k,v in (("ridge",RIDGE),("min_count",MIN_COUNT),("score_gate",SCORE_GATE),("point_gate",POINT_GATE)))):
        raise ValueError("Candidate provenance mismatch")
    if any(x["run"]==run or max(x["seed_start"],START)<min(x["seed_stop"],START+N) for x in runs):
        raise ValueError("Duplicate tactical source")
    if any(max(a,START)<min(b,START+N) for a,b in m["reserved_ranges"]):
        raise ValueError("Training overlaps reserved evaluation")
    if any(max(x["seed_start"],START)<min(x["seed_stop"],START+N) for x in m["paired_runs"]):
        raise ValueError("Training overlaps historical paired data")
    for loader in (load_turn_memory,load_resource,load_tactical):
        a,b=loader(root)
        if any(START<=r["seed"]<START+N for r in a+b):raise ValueError("Existing seed overlap")
    rows=[];records=[];seen=set()
    for w in range(WORKERS):
        p=source/f"tactics-{w}.json";d=json.loads(p.read_text());counts=Counter(r["event"]["kind"] for r in d["rows"])
        if (d["reference"]!=REFERENCE or d["rule_sha"]!=FROZEN_HASH or d["memory_sha"]!=MEMORY_SHA
            or d["train"]!=m["paired_roster"] or d["equivalence"]!=12
            or any(counts[k]!=min(CAP,d["eligible"][k]) for k in KINDS)):
            raise ValueError("Invalid tactical source shard")
        seeds={s for *_,ss in jobs(w) for s in ss}
        for r in d["rows"]:
            key=(r["seed"],r["event"]["kind"])
            if r["seed"] not in seeds or key in seen:raise ValueError("Invalid tactical seed")
            validate(r);seen.add(key);rows.append(r)
        records.append(p)
    train=[r for r in rows if r["seed"]%5!=0];dev=[r for r in rows if r["seed"]%5==0]
    if (len(rows)!=report["states"] or len(train)!=report["fit_states"] or len(dev)!=report["development_states"]
        or candidate["fit_states"]!=len(train)):raise ValueError("Wrong training partition")
    expected=fit(train)
    if set(expected)!=set(candidate["models"]):raise ValueError("Tactical model families mismatch")
    for k,v in expected.items():
        m1=candidate["models"][k]
        if m1["n"]!=v["n"] or any(not np.allclose(m1[field],v[field],rtol=1e-9,atol=1e-9) for field in ("scale","coef")):
            raise ValueError("Model not reproducible from training subset")
    paths=[]
    for w,p in enumerate(records):
        x=add(root,m,p,f"training/tactical-value-v1/{run}/part-{w:03d}.json.gz","train_tactical_value",330,
            run=run,compress=True,artifact_name=f"tactics330-{w}");paths.append(x["path"])
    add(root,m,rp,f"diagnostics/330/{run}/metrics330.json.gz","diagnostic_only",330,run=run,compress=True,artifact_name="metrics330")
    add(root,m,cp,"models/candidate330.json","checkpoint",330,run=run,artifact_name="metrics330")
    runs.append(dict(run=run,stage=330,schema=SCHEMA,reference=REFERENCE,rule_sha=FROZEN_HASH,
        seed_start=START,seed_stop=START+N,states=len(rows),files=paths,partition_rule="seed % 5 == 0 development only"))
    write_manifest(root,m);train,dev=load_tactical(root)
    print("TACTICAL330_ARCHIVE",json.dumps(dict(run=run,states=len(rows),fit=len(train),development=len(dev))))

if __name__=="__main__":archive(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]))
