"""Archive evaluation on predeclared reused rosters, strictly new seed range."""
from pathlib import Path
import json
import sys
from tools.memory305 import manifest_at,write_manifest,add
from tools.append310 import load_turn_memory
from tools.archive325 import load_resource
from tools.archive330 import load_tactical
from tools.analysis340 import (START,N,WORKERS,MEMORY_SHA,FROZEN_HASH,MAIN_SHA,NEURAL195_SHA,
    valid,validate_audits,jobs,assert_frozen)


def archive(root,source,run):
    assert_frozen()
    m=manifest_at(root);runs=m.setdefault("evaluation_runs",[])
    p=source/"metrics340.json";report=json.loads(p.read_text())
    expected={"reference":NEURAL195_SHA,"memory_sha":MEMORY_SHA,"rule_sha":FROZEN_HASH,
        "main_sha":MAIN_SHA,"train":m["paired_roster"]}
    if any(report[k]!=v for k,v in expected.items()) or report["fit_on_validation"] is not False or report["promoted"] is not False or report["paired_games"]!=N:
        raise ValueError("Invalid transfer report")
    if any(x["run"]==run for x in runs) or any(max(a,START)<min(b,START+N) for a,b in m["reserved_ranges"]):
        raise ValueError("Duplicate or overlapping evaluation seeds")
    if any(max(x["seed_start"],START)<min(x["seed_stop"],START+N) for x in m["paired_runs"]):
        raise ValueError("Overlaps prior training")
    for loader in (load_turn_memory,load_resource,load_tactical):
        a,b=loader(root)
        if any(START<=r["seed"]<START+N for r in a+b):raise ValueError("Overlaps training")
    earlier={x["stage"]:x for x in runs}
    if 315 not in earlier or 320 not in earlier or 335 not in earlier:
        raise ValueError("Missing prior evidence")
    rosters=earlier[315]["rosters"]+earlier[320]["rosters"]
    if report["rosters"]!=rosters:raise ValueError("Transfer hyperparameters or roster changed")
    learn=m["paired_roster"];neural_train=report["neural_train"]
    if (len(set(neural_train))!=64 or not set(neural_train)<=set(learn) or set(sum(rosters,[]))&set(learn)):
        raise ValueError("Training roster contamination")
    files=[];states=0
    for w in range(WORKERS):
        f=source/f"transfer-{w}.json";d=json.loads(f.read_text())
        if (any(d[k]!=v for k,v in expected.items()) or d["rosters"]!=rosters or d["neural_train"]!=neural_train
            or [r["seed"] for r in d["rows"]]!=[s for *_,ss in jobs(w) for s in ss]):
            raise ValueError("Invalid shard")
        for r in d["rows"]:valid(r)
        validate_audits(d);states+=sum(r["quality"] is not None for r in d["rows"]);files.append(f)
    if states!=report["results"]["all"]["quality"]["states"]:raise ValueError("Missing paired decision evidence")
    paths=[]
    for w,f in enumerate(files):
        x=add(root,m,f,f"evaluation/340/{run}/{f.name}.gz","evaluation_only",340,run=run,
            compress=True,artifact_name=f"transfer340-{w}");paths.append(x["path"])
    x=add(root,m,p,f"evaluation/340/{run}/metrics340.json.gz","evaluation_only",340,run=run,
        compress=True,artifact_name="metrics340");paths.append(x["path"])
    m["reserved_ranges"].append([START,START+N])
    runs.append(dict(run=run,stage=340,reference=NEURAL195_SHA,rule_sha=FROZEN_HASH,main_sha=MAIN_SHA,
        seed_start=START,seed_stop=START+N,paired_games=N,rosters=rosters,files=paths,role="evaluation_only",
        fit_on_validation=False,reused_roster_stages=[315,320]))
    write_manifest(root,m)
    print("TRANSFER340_ARCHIVE",json.dumps(dict(run=run,paired_groups=N,states=states,role="evaluation_only")))

if __name__=="__main__":archive(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]))
