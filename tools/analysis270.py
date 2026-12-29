"""Paired contrasts in percentage points. Positive means better than 215."""
from pathlib import Path
import json
from tools.schedule260 import eval_schedule

MODES=("prior","attach","retreat","both")
SCORE={"left":1,"draw":.5,"right":0}


def seeds(group):
    start=410000000+group*40
    return range(start,start+40)


def summarize(rows):
    total=[sum(SCORE[r[1][i]] for r in rows) for i in range(4)]
    a,b,c,d=total
    return dict(n=len(rows),points=total,delta_pp=[100*(x-a)/len(rows) for x in total[1:]],
                interaction_pp=100*(d-b-c+a)/len(rows))


def report():
    buckets={"all":[],"mirror":[],"cross":[]}
    sig=None
    for w in range(20):
        data=json.loads(Path(f"paired-{w}.json").read_text())
        if not data["signature"] or (w and data["signature"]!=sig):
            raise ValueError("Model mismatch")
        sig=data["signature"]
        rows=data["rows"]
        if len(rows)!=1000:
            raise ValueError("Incomplete shard")
        for k,(group,i,j,_) in enumerate(eval_schedule(w)):
            batch=rows[k*40:(k+1)*40]
            if [r[0] for r in batch]!=list(seeds(group)):
                raise ValueError("Seed mismatch")
            for row in batch:
                if len(row[1])!=4 or row[2] not in ("same","attach","retreat"):
                    raise ValueError("Invalid observation")
                for tag in ("all","mirror" if i==j else "cross",f"panel{w//4}","first_"+row[2]):
                    buckets.setdefault(tag,[]).append(row)
    result={k:summarize(v) for k,v in buckets.items()}
    Path("metrics270.json").write_text(json.dumps(dict(modes=MODES,results=result,signature=sig)))
    print("RESULT270",result)


if __name__=="__main__":
    report()
