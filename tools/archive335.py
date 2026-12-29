"""Keep production comparisons strictly evaluation-only."""
from pathlib import Path
import json
import sys
from tools.memory305 import manifest_at,write_manifest,add
from tools.append310 import load_turn_memory
from tools.archive325 import load_resource
from tools.archive330 import load_tactical
from tools.analysis335 import (START,N,WORKERS,REFERENCE,MEMORY_SHA,FROZEN_HASH,MAIN_SHA,
    NEURAL195_SHA,valid,jobs,assert_frozen)


def archive(root,source,run):
    assert_frozen()
    m=manifest_at(root);runs=m.setdefault("evaluation_runs",[])
    p=source/"metrics335.json";report=json.loads(p.read_text())
    for k,v in (("reference",REFERENCE),("memory_sha",MEMORY_SHA),("rule_sha",FROZEN_HASH),
                ("main_sha",MAIN_SHA),("neural195_sha",NEURAL195_SHA),("train",m["paired_roster"])):
        if report[k]!=v:raise ValueError("Report provenance mismatch")
    if report["fit_on_validation"] is not False or report["promoted"] is not False or report["paired_groups"]!=N:
        raise ValueError("Not a complete evaluation")
    if any(x["run"]==run for x in runs) or any(max(a,START)<min(b,START+N) for a,b in m["reserved_ranges"]):
        raise ValueError("Reserved run already present")
    if any(max(x["seed_start"],START)<min(x["seed_stop"],START+N) for x in m["paired_runs"]):
        raise ValueError("Overlaps historical training")
    for loader in (load_turn_memory,load_resource,load_tactical):
        a,b=loader(root)
        if any(START<=r["seed"]<START+N for r in a+b):raise ValueError("Overlaps training state")
    panels=report["rosters"];learn=m["paired_roster"]
    if (len(panels)!=2 or any(len(x)!=20 or len(set(x))!=20 for x in panels)
        or set(panels[0])&set(panels[1]) or set(panels[0]+panels[1])&set(learn)):
        raise ValueError("Invalid release holdout")
    for x in runs:
        if set(panels[0]+panels[1])&{k for panel in x.get("rosters",[]) for k in panel}:
            raise ValueError("Overlaps earlier reserved panels")
    files=[];states=0
    for w in range(WORKERS):
        f=source/f"release-{w}.json";d=json.loads(f.read_text())
        for k,v in (("reference",REFERENCE),("memory_sha",MEMORY_SHA),("rule_sha",FROZEN_HASH),
                    ("main_sha",MAIN_SHA),("neural195_sha",NEURAL195_SHA),("train",learn),("rosters",panels)):
            if d[k]!=v:raise ValueError("Shard provenance mismatch")
        if [r["seed"] for r in d["rows"]]!=[s for *_,ss in jobs(w) for s in ss]:
            raise ValueError("Missing seeds")
        for r in d["rows"]:valid(r)
        states+=sum(r["quality"] is not None for r in d["rows"]);files.append(f)
    if states!=report["results"]["all"]["first_decision_quality"]["states"]:raise ValueError("Decision count mismatch")
    paths=[]
    for w,f in enumerate(files):
        x=add(root,m,f,f"evaluation/335/{run}/{f.name}.gz","evaluation_only",335,run=run,
              compress=True,artifact_name=f"release335-{w}");paths.append(x["path"])
    x=add(root,m,p,f"evaluation/335/{run}/metrics335.json.gz","evaluation_only",335,run=run,
        compress=True,artifact_name="metrics335");paths.append(x["path"])
    m["reserved_ranges"].append([START,START+N])
    runs.append(dict(run=run,stage=335,reference=REFERENCE,rule_sha=FROZEN_HASH,main_sha=MAIN_SHA,
        seed_start=START,seed_stop=START+N,paired_games=N,rosters=panels,files=paths,role="evaluation_only",fit_on_validation=False))
    write_manifest(root,m)
    print("RELEASE335_ARCHIVE",json.dumps(dict(run=run,paired_groups=N,states=states,role="evaluation_only")))

if __name__=="__main__":archive(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]))
