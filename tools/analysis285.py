"""A fixed five-arm development benchmark, not an independent holdout."""
from collections import defaultdict
import json
import math
from pathlib import Path
from tools.analysis280 import jobs as training_jobs
from tools.gate285 import MODES

START=442_000_000
PER_GROUP=32
N=16_000
SCORE={"left":1.,"draw":.5,"right":0.}
KINDS=("attach","retreat")


def jobs(worker):
    for k,(i,j,_) in enumerate(training_jobs(worker)):
        g=worker*25+k
        yield i,j,range(START+g*PER_GROUP,START+(g+1)*PER_GROUP)


def summarize(rows):
    if not rows:
        return dict(n=0)
    n=len(rows)
    points=[sum(SCORE[r[2][1][k]] for r in rows) for k in range(5)]
    groups=defaultdict(list)
    for i,j,row in rows:
        v=[SCORE[o] for o in row[1]]
        groups[tuple(sorted((i,j)))].append([z-v[0] for z in v[1:]])
    delta=[100*(v-points[0])/n for v in points[1:]]
    ci=[]
    for k,m in enumerate(delta):
        if len(groups)<2:
            ci.append(None)
            continue
        residual=[sum(v[k]-m/100 for v in block) for block in groups.values()]
        se=100*math.sqrt(len(groups)/(len(groups)-1)*sum(v*v for v in residual))/n
        ci.append([m-1.96*se,m+1.96*se])
    change=[dict(better=sum(SCORE[r[2][1][k]]>SCORE[r[2][1][0]] for r in rows),
                 worse=sum(SCORE[r[2][1][k]]<SCORE[r[2][1][0]] for r in rows))
            for k in range(1,5)]
    totals={MODES[k+2]:{kind:sum(r[2][2][k].get(kind,0) for r in rows) for kind in KINDS}
            for k in range(3)}
    return dict(n=n,points=points,delta_pp=delta,clusters=len(groups),
                ci95_exploratory_pp=ci,changes=change,interventions=totals)


def report():
    buckets=defaultdict(list)
    signature=None
    for w in range(20):
        d=json.loads(Path(f"gate-{w}.json").read_text())
        if not d["signature"] or (w and d["signature"]!=signature):
            raise ValueError("Incompatible model shard")
        signature=d["signature"]
        rows=d["rows"]
        if len(rows)!=25*PER_GROUP:
            raise ValueError("Incomplete shard")
        for k,(i,j,seeds) in enumerate(jobs(w)):
            block=rows[k*PER_GROUP:(k+1)*PER_GROUP]
            if [r[0] for r in block]!=list(seeds):
                raise ValueError("Seed mismatch")
            for row in block:
                if len(row)!=3 or len(row[1])!=5 or any(v not in SCORE for v in row[1]) or len(row[2])!=3:
                    raise ValueError("Invalid row")
                for t,counts in enumerate(row[2]):
                    if (not isinstance(counts,dict) or set(counts)-set(KINDS) or
                            any(not isinstance(x,int) or x<0 for x in counts.values()) or
                            (t==0 and counts.get("retreat",0)) or (t==1 and counts.get("attach",0))):
                        raise ValueError("Invalid gate telemetry")
                for k in range(3):
                    if not sum(row[2][k].values()) and row[1][k+2]!=row[1][0]:
                        raise ValueError("Outcome changed without a gate intervention")
                for bucket in ("all","mirror" if i==j else "cross",f"block{w//4}"):
                    buckets[bucket].append((i,j,row))
    if len(buckets["all"])!=N:
        raise ValueError("Incomplete development benchmark")
    result={k:summarize(v) for k,v in buckets.items()}
    summary=dict(modes=MODES,results=result,signature=signature,seed_start=START,
                 seed_count=N,simulations=N*len(MODES),training_only=True,promoted=False)
    Path("metrics285.json").write_text(json.dumps(summary,allow_nan=False))
    print("RESULT285",json.dumps(result,allow_nan=False))


if __name__=="__main__":
    report()
