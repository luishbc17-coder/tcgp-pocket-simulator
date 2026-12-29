"""Aggregate training-only direct boundary experiments; report, not a fit."""
from collections import defaultdict
import json
from pathlib import Path

START=432_000_000
GROUPS=500
PER_GROUP=40
WORKERS=20
SCORE={"left":1.0,"draw":.5,"right":0.0}
KINDS=("attach","retreat")


def jobs(worker):
    if not 0<=worker<WORKERS:
        raise ValueError("Invalid worker")
    for g in range(worker*25,(worker+1)*25):
        i=g%96
        j=i if g%10==0 else (i+1+(g//96*17+i*11)%95)%96
        yield i,j,range(START+g*PER_GROUP,START+(g+1)*PER_GROUP)


def transition(kind,event):
    def label(slot):
        if slot is None:
            return "none"
        return "active" if slot==0 else "bench"
    a,b=event["old"][0],event["new"][0]
    if kind=="retreat":
        return ("stay" if a is None else "move")+"_to_"+("stay" if b is None else "move")
    return label(a)+"_to_"+label(b)


def summarize(rows):
    n=len(rows)
    if not n:
        return dict(n=0)
    d=[SCORE[r["outcome"]]-SCORE[base] for base,r in rows]
    return dict(n=n,delta_pp=100*sum(d)/n,better=sum(x>0 for x in d),
                worse=sum(x<0 for x in d),same=sum(x==0 for x in d),
                terminal_mean_delta=[sum(r["terminal_delta"][k] for _,r in rows)/n for k in range(4)],
                later_standard_action=[sum(r[k] for _,r in rows) for k in ("baseline_later","alternate_later")])


def report():
    buckets=defaultdict(list)
    signature=None
    count=0
    for worker in range(WORKERS):
        payload=json.loads(Path(f"boundary-{worker}.json").read_text())
        if not payload["signature"] or (worker and payload["signature"]!=signature):
            raise ValueError("Model mismatch")
        signature=payload["signature"]
        rows=payload["rows"]
        if len(rows)!=25*PER_GROUP:
            raise ValueError("Incomplete shard")
        for k,(i,j,seeds) in enumerate(jobs(worker)):
            group=rows[k*PER_GROUP:(k+1)*PER_GROUP]
            if [r["seed"] for r in group]!=list(seeds):
                raise ValueError("Seed mismatch")
            for r in group:
                count+=1
                if r["baseline"] not in SCORE or set(r["events"])-set(KINDS):
                    raise ValueError("Invalid baseline")
                for kind,e in r["events"].items():
                    event=e["event"]
                    if (event["kind"]!=kind or e["outcome"] not in SCORE or
                            len(e["terminal_delta"])!=4 or event["old"][0]==event["new"][0]):
                        raise ValueError("Invalid intervention")
                    item=(r["baseline"],e)
                    buckets[kind].append(item)
                    buckets[kind+"/"+transition(kind,event)].append(item)
                    # Projected risk, damage and cost recorded from public options.
                    for label,index in (("risk",5),("damage",2),("cost",6)):
                        change=event["new"][index]-event["old"][index]
                        tag="higher" if change>0 else "lower" if change<0 else "same"
                        buckets[kind+"/"+label+"_"+tag].append(item)
    if count!=GROUPS*PER_GROUP:
        raise ValueError("Incomplete baseline games")
    results={k:summarize(v) for k,v in sorted(buckets.items())}
    for kind in KINDS:
        results.setdefault(kind,dict(n=0))
    total=count+sum(results[k]["n"] for k in KINDS)
    out=dict(training_only=True,seed_start=START,baseline_games=count,simulations=total,
             candidate_signature=signature,results=results,promoted=False,
             terminal_fields=["own_points","opponent_points","half_turns","own_remaining_energy"])
    Path("metrics280.json").write_text(json.dumps(out,allow_nan=False))
    print("RESULT280",json.dumps(out,allow_nan=False))


if __name__=="__main__":
    report()
