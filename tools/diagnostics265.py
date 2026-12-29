"""Reconcile paired transitions by ordered matchup. No fitting on evaluation data."""
import json
from pathlib import Path
from collections import defaultdict
import numpy as np
from tools.report260 import read_worker
from tools.schedule260 import eval_schedule


def transitions(rows):
    old, new = rows[:,1], rows[:,4]
    changes = {a+b: int(((old==i/2) & (new==j/2)).sum())
               for i,a in enumerate("RDW") for j,b in enumerate("RDW")}
    if sum(changes.values()) != len(rows):
        raise ValueError("Invalid outcomes")
    return dict(n=len(rows), points=float((new-old).sum()),
                pp=float(100*(new-old).mean()), changes=changes)


def run():
    source=json.loads(Path("metrics260.json").read_text())
    pairs=defaultdict(list)
    for worker in range(20):
        _,scores=read_worker(Path(f"eval-{worker}.json"),worker,source["signature"])
        for group,i,j,_ in eval_schedule(worker):
            pairs[i,j].append(scores[group%25])
    if len(pairs)!=180:
        raise ValueError("Incomplete matchup coverage")
    groups=[]
    for (i,j),blocks in sorted(pairs.items()):
        groups.append(dict(left=i,right=j,blocks=[float((b[:,4]-b[:,1]).sum()) for b in blocks],
                           **transitions(np.concatenate(blocks))))
    summary={}
    for key in ("mirror","cross","all"):
        rows=np.concatenate([b for (i,j),blocks in pairs.items()
                             if key=="all" or (i==j)==(key=="mirror") for b in blocks])
        summary[key]=transitions(rows)
    totals=source["overall"]["final_vs"]["prior215"]
    full=summary["all"]
    if (full["n"]!=100000 or not np.isclose(full["pp"],totals["score_delta_pp"])
            or sum(g["points"] for g in groups)!=full["points"]
            or sum(full["changes"][k] for k in ("WD","WR","DR"))!=totals["regressed"]
            or sum(full["changes"][k] for k in ("DW","RW","RD"))!=totals["improved"]):
        raise ValueError("Mismatch with 260")
    groups.sort(key=lambda x:x["points"])
    Path("metrics265.json").write_text(json.dumps(dict(summary=summary,groups=groups,
        signature=source["signature"]),allow_nan=False))
    print("RESULT265",summary,groups[:2])


if __name__=="__main__":
    run()
