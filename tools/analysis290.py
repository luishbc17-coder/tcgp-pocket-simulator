"""Frozen energy-gate validation; no selection, tuning or promotion on results."""
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
import hashlib
import json
import math

START=452_000_000
PER_GROUP=40
GROUPS_PER_WORKER=50
WORKERS=20
N=40_000
CANDIDATE_SIGNATURE="b2ea869236d4d138172a98e1493d9891e5e1b2aa3fb25cb3b7f8442f8ade0f6b"
GATE_SHA="eb4c76af2e47491168c389bf3a60ebbb16996851d5b045eb2509dc349416b309"
OPPONENTS=("strategic","planning")
SCORE={"left":1.,"draw":.5,"right":0.}


def roster(keys,learn):
    # Panel 0 is comparable to #115/#116. Panel 1 did not participate in
    # #113–#118. Both are disjoint from the 96 fitting deck signatures.
    # They are not claimed never to have been used in earlier project eras.
    panels=(keys[296:326],keys[16:46])
    if (any(len(p)!=30 or len(set(p))!=30 for p in panels) or
            set(panels[0])&set(panels[1]) or set(learn)&set(panels[0]+panels[1])):
        raise ValueError("Invalid reserved deck rosters")
    return panels


def assert_frozen(path):
    if hashlib.sha256(Path(path).read_bytes()).hexdigest()!=GATE_SHA:
        raise ValueError("Frozen energy gate changed")


def pairs(panel):
    rng=Random(2900+panel)
    order=list(range(30))
    offsets=list(range(1,30))
    rng.shuffle(order)
    rng.shuffle(offsets)
    cross=[]
    for k in range(225):
        round_id,pos=divmod(k,30)
        cross.append((order[pos],order[(pos+offsets[round_id])%30]))
    seq=cross+[(i,i) for i in order[:25]]
    rng.shuffle(seq)
    return seq


def jobs(worker):
    if not 0<=worker<WORKERS:
        raise ValueError("Invalid worker")
    cohort,part=divmod(worker,5)
    panel,opponent=divmod(cohort,2)
    schedule=pairs(panel)
    for k in range(GROUPS_PER_WORKER):
        i,j=schedule[part*GROUPS_PER_WORKER+k]
        g=worker*GROUPS_PER_WORKER+k
        yield panel,opponent,i,j,range(START+g*PER_GROUP,START+(g+1)*PER_GROUP)


def summarize(rows):
    n=len(rows)
    if not n:
        return dict(n=0)
    base=sum(SCORE[row[1]] for *_,row in rows)
    trial=sum(SCORE[row[2]] for *_,row in rows)
    delta=(trial-base)/n
    clusters=defaultdict(list)
    for panel,opp,i,j,row in rows:
        clusters[(panel,*sorted((i,j)))].append(SCORE[row[2]]-SCORE[row[1]])
    residual=[sum(x-delta for x in block) for block in clusters.values()]
    ci=None
    if len(clusters)>1:
        se=math.sqrt(len(clusters)/(len(clusters)-1)*sum(r*r for r in residual))/n
        ci=[100*(delta-1.96*se),100*(delta+1.96*se)]
    return dict(n=n,points=[base,trial],score_pct=[100*base/n,100*trial/n],
                delta_pp=100*delta,relative_pct=100*(trial-base)/base if base else None,
                better=sum(SCORE[row[2]]>SCORE[row[1]] for *_,row in rows),
                worse=sum(SCORE[row[2]]<SCORE[row[1]] for *_,row in rows),
                unchanged=sum(row[2]==row[1] for *_,row in rows),
                interventions=sum(row[3] for *_,row in rows),
                outcomes=[dict(Counter(row[k] for *_,row in rows)) for k in (1,2)],
                clusters=len(clusters),ci95_exploratory_pp=ci)


def report():
    assert_frozen("tools/gate285.py")
    buckets=defaultdict(list)
    rosters=None
    for w in range(WORKERS):
        d=json.loads(Path(f"validate-{w}.json").read_text())
        if d["signature"]!=CANDIDATE_SIGNATURE or d["gate_sha"]!=GATE_SHA:
            raise ValueError("Frozen model/policy mismatch")
        if (len(d["rosters"])!=2 or any(len(p)!=30 or len(set(p))!=30 for p in d["rosters"]) or
                set(d["rosters"][0])&set(d["rosters"][1]) or (w and rosters!=d["rosters"])):
            raise ValueError("Inconsistent validation rosters")
        rosters=d["rosters"]
        rows=d["rows"]
        if len(rows)!=GROUPS_PER_WORKER*PER_GROUP:
            raise ValueError("Incomplete validation shard")
        for k,(panel,opp,i,j,seeds) in enumerate(jobs(w)):
            block=rows[k*PER_GROUP:(k+1)*PER_GROUP]
            if [r[0] for r in block]!=list(seeds):
                raise ValueError("Seed mismatch")
            for row in block:
                if (len(row)!=4 or row[1] not in SCORE or row[2] not in SCORE or
                        not isinstance(row[3],int) or row[3]<0 or (row[3]==0 and row[1]!=row[2])):
                    raise ValueError("Invalid paired observation")
                item=(panel,opp,i,j,row)
                for tag in ("all",f"panel{panel}",OPPONENTS[opp],f"panel{panel}_{OPPONENTS[opp]}",
                            "mirror" if i==j else "cross"):
                    buckets[tag].append(item)
    if len(buckets["all"])!=N:
        raise ValueError("Incomplete validation")
    results={k:summarize(v) for k,v in buckets.items()}
    overall=results["all"]
    cohort_keys=[f"panel{p}_{o}" for p in range(2) for o in OPPONENTS]
    criteria=dict(positive_interval=bool(overall["ci95_exploratory_pp"] and overall["ci95_exploratory_pp"][0]>0),
                  every_cohort_nonnegative=all(results[k]["delta_pp"]>=0 for k in cohort_keys),
                  every_cohort_intervened=all(results[k]["interventions"]>0 for k in cohort_keys),
                  gain_3_relative_pct=bool(overall["relative_pct"] is not None and overall["relative_pct"]>=3),
                  gain_3_pp=overall["delta_pp"]>=3)
    out=dict(modes=["prior215","energy_gate"],signature=CANDIDATE_SIGNATURE,
             gate_sha=GATE_SHA,results=results,criteria=criteria,seed_start=START,
             seed_count=N,simulations=2*N,rosters=rosters,fit_on_validation=False,promoted=False)
    Path("metrics290.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT290",json.dumps(out,allow_nan=False))


if __name__=="__main__":
    report()
