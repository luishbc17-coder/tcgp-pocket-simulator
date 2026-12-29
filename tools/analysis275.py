"""Paired score deltas, directed matchups and exploratory cluster intervals."""
from collections import defaultdict
from pathlib import Path
import json
import math
from tools.schedule260 import eval_schedule

MODES = ("prior", "attach", "retreat", "both", "once")
SCORE = {"left": 1., "draw": .5, "right": 0.}
PER_GROUP = 32
START = 421_000_000


def seeds(group):
    if not 0 <= group < 500:
        raise ValueError("Invalid group")
    return range(START+group*PER_GROUP, START+(group+1)*PER_GROUP)


def summarize(rows):
    if not rows:
        return dict(n=0)
    n = len(rows)
    vals = [[SCORE[x] for x in row[1]] for _, _, row in rows]
    points = [sum(v[k] for v in vals) for k in range(5)]
    deltas = [(100*(s-points[0])/n) for s in points[1:]]
    groups = defaultdict(list)
    for (i, j, _), v in zip(rows, vals):
        groups[tuple(sorted((i,j)))].append([v[k]-v[0] for k in range(1,5)])
    intervals = []
    for k, delta in enumerate(deltas):
        if len(groups) <= 1:
            intervals.append(None)
            continue
        # Cluster-robust descriptive SE, allowing both directions and repeated
        # blocks to be dependent. Not a confirmatory inference over new decks.
        mean = delta/100
        residuals = [sum(v[k]-mean for v in g) for g in groups.values()]
        se = 100*math.sqrt(len(groups)/(len(groups)-1)*sum(x*x for x in residuals))/n
        intervals.append([delta-1.96*se, delta+1.96*se])
    changes = [dict(better=sum(v[k]>v[0] for v in vals),
                    worse=sum(v[k]<v[0] for v in vals))
               for k in range(1,5)]
    return dict(n=n, points=points, delta_pp=deltas, clusters=len(groups),
                ci95_exploratory_pp=intervals, changes=changes,
                interaction_pp=deltas[2]-deltas[0]-deltas[1],
                once_terminal_mean_delta=[sum(row[3][k] for _,_,row in rows)/n for k in range(4)])


def report():
    buckets = defaultdict(list)
    by_pair = defaultdict(list)
    sig = None
    roster = None
    for w in range(20):
        d = json.loads(Path(f"replicate-{w}.json").read_text())
        if not d["signature"] or (w and d["signature"] != sig):
            raise ValueError("Model mismatch")
        sig = d["signature"]
        if len(d["roster"])!=30 or len(set(d["roster"]))!=30 or (w and d["roster"]!=roster):
            raise ValueError("Roster mismatch")
        roster = d["roster"]
        rows = d["rows"]
        if len(rows) != 25*PER_GROUP:
            raise ValueError("Incomplete shard")
        for k,(group,i,j,_) in enumerate(eval_schedule(w)):
            batch = rows[k*PER_GROUP:(k+1)*PER_GROUP]
            if [r[0] for r in batch] != list(seeds(group)):
                raise ValueError("Seed mismatch")
            for row in batch:
                if len(row) != 4 or len(row[1]) != 5 or any(x not in SCORE for x in row[1]):
                    raise ValueError("Invalid outcome")
                event = row[2]
                kind = event["kind"] if event else "same"
                if kind not in ("same","attach","retreat") or (not event and len(set(row[1]))!=1):
                    raise ValueError("Invalid divergence")
                if len(row[3]) != 4 or not all(isinstance(v,int) for v in row[3]):
                    raise ValueError("Invalid terminal telemetry")
                if event and (len(event["old"])!=8 or len(event["new"])!=8 or event["old"][0]==event["new"][0]):
                    raise ValueError("Invalid candidate")
                item = (i,j,row)
                by_pair[(i,j)].append(item)
                for tag in ("all","mirror" if i==j else "cross",f"panel{w//4}","first_"+kind):
                    buckets[tag].append(item)
    result = {k:summarize(v) for k,v in buckets.items()}
    result.update({k:dict(n=0) for k in ("first_same","first_attach","first_retreat") if k not in result})
    historical = json.loads(Path("metrics265.json").read_text())
    past = {(r["left"],r["right"]):r for r in historical["groups"]}
    if len(by_pair)!=180 or set(past)!=set(by_pair):
        raise ValueError("Mismatched historical matchups")
    pairs = [dict(left=i,right=j,left_name=roster[i],right_name=roster[j],
                  historical_265_pp=past[i,j]["pp"], historical_265_n=past[i,j]["n"],
                  **summarize(v)) for (i,j),v in sorted(by_pair.items())]
    output = dict(modes=MODES, signature=sig, results=result, pairs=pairs,
                  seed_start=START, seed_count=500*PER_GROUP, simulations=500*PER_GROUP*len(MODES),
                  terminal_fields=["own_points","opponent_points","half_turns","own_remaining_energy"],
                  roster=roster, promoted=False)
    Path("metrics275.json").write_text(json.dumps(output,allow_nan=False))
    print("RESULT275", json.dumps(result,allow_nan=False))


if __name__ == "__main__":
    report()
