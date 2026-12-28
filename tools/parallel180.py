"""Seven synchronous policy-gradient workers and a separate frozen evaluation."""
from collections import Counter
from itertools import combinations
from pathlib import Path
from random import Random
import hashlib
import json
import math
import sys
from tools.energy170 import FEATURES, learner, validate
from tools.mobility175 import MOVE, mobility

# Each worker trains the same weights against a differently biased sparring partner.
PROFILES = {
    "offense": ({"damage": .8, "ko": .6}, {"damage_delta": .8}),
    "defense": ({"survival": .9, "risk": -.8}, {"risk_delta": .9}),
    "energy": ({"active": .7, "attack": .6}, {"cost": -.7}),
    "mobility": ({"cost": .6}, {"bias": .9}),
    "setup": ({"bench": .6, "setup": .9}, {"cost": -.4}),
    "general": ({}, {}),
    "explore": ({}, {}),
}
DIMS = (len(FEATURES), len(MOVE))


def schedule(worker):
    if worker not in range(7):
        raise ValueError("Unknown worker")
    for i in range(16):
        yield i, (i+worker+1)%16, 176000000+worker*10000+i*100, 64 if i<10 else 60


def partner(weights, worker):
    shifts = list(PROFILES.values())[worker]
    return [[(0.15*w if worker==6 else w+shift.get(name,0.0))
             for name,w in zip(names,vector)]
            for names,vector,shift in zip((FEATURES,MOVE),weights,shifts)]


def policy(base, weights, seed, energy, retreat):
    rng = Random(seed) if seed is not None else None
    return mobility(learner(base,weights[0],rng,energy),weights[1],rng,retreat)


def reduce_workers(parts, signature, initial):
    if len(parts)!=7 or sorted(p["worker"] for p in parts)!=list(range(7)):
        raise ValueError("Need seven distinct workers")
    total = [[0.0]*n for n in DIMS]
    for p in sorted(parts,key=lambda x:x["worker"]):
        if (p["signature"]!=signature or p["games"]!=1000 or p["invalid"]!=0
                or tuple(map(len,p["gradient"]))!=DIMS
                or sum(p["outcomes"].values())!=1000):
            raise ValueError("Invalid or incompatible shard")
        for vec,delta in zip(total,p["gradient"]):
            for j,v in enumerate(delta):
                if not math.isfinite(v):
                    raise ValueError("Non-finite gradient")
                vec[j] += v
    return [[max(-1.,min(1.,w+2*d/7000)) for w,d in zip(start,grad)]
            for start,grad in zip(initial,total)]


def run(path, task):
    from tools.prospective68 import eligible_decks, audit_registered_decks
    from gameplay_catalog import compile_deck, evolution_line_map
    from batch_runner import MODE_AGENTS, run_technical_batch
    from tools.preference143 import paired_metrics
    raw = Path(path).read_bytes()
    catalog = json.loads(raw)
    decks, pool = eligible_decks(), {}
    for name, info in audit_registered_decks(catalog,12,diverse=True)["decks"].items():
        if info["eligible"]:
            pool.setdefault(info["signature"],decks[name])
    keys = sorted(pool,key=lambda s:hashlib.sha256(s.encode()).digest())
    train = keys[:16]
    prior = Path("prior/mobility175.json").read_bytes()
    saved = json.loads(prior)
    e = saved["energy"]
    if (e["train"]!=train or e["features"]!=FEATURES or saved["move_features"]!=MOVE
            or saved["move_epoch"]!=2 or e["epoch"]!=2
            or e["catalog"]!=hashlib.sha256(raw).hexdigest()):
        raise ValueError("Parent mismatch")
    initial = [e["weights"],saved["move_weights"]]
    if tuple(map(len,initial))!=DIMS or not all(abs(w)<=1 for v in initial for w in v):
        raise ValueError("Bad initial weights")
    signature = hashlib.sha256(prior+Path(__file__).read_bytes()).hexdigest()
    lines = evolution_line_map(catalog)
    base = MODE_AGENTS["planning"]

    def play(x,y,seed,games,left_agent,right_agent):
        a,b = pool[x],pool[y]
        left,el = compile_deck(a["cards"],catalog)
        right,er = compile_deck(b["cards"],catalog)
        if el or er:
            raise ValueError("Invalid decks")
        data = {}
        result = run_technical_batch(left,right,energy_left=tuple(a["energy_types"]),
            energy_right=tuple(b["energy_types"]),left_payload=a,right_payload=b,
            games=games,seed=seed,line_map=lines,keep_replay=False,collect_details=False,
            agent_modes=("planning","planning"),agent_factories=(left_agent,right_agent),
            policy_ids=(left_agent.__name__,right_agent.__name__),
            experience_sink=lambda s,i,o,r:data.update({s:(o,r)}))
        validate(result,data,seed,games)
        return data

    if task!="evaluate":
        worker = int(task)
        grad = [[0.0]*n for n in DIMS]
        counts, outcomes = Counter(), Counter()
        for i,j,start,games in schedule(worker):
            left = policy(base,initial,start+1000000,Counter(),Counter())
            right = policy(base,partner(initial,worker),start+2000000,Counter(),Counter())
            data = play(train[i],train[j],start,games,left,right)
            for outcome, vectors in data.values():
                outcomes[outcome] += 1
                reward = {"left":1,"right":-1,"draw":0}[outcome]
                for v in vectors:
                    k = DIMS.index(len(v))
                    counts[("energy","retreat")[k]] += 1
                    for idx,x in enumerate(v):
                        grad[k][idx] += reward*x
        part = dict(worker=worker,profile=list(PROFILES)[worker],signature=signature,
                    gradient=grad,games=sum(outcomes.values()),outcomes=outcomes,invalid=0,counts=counts)
        Path(f"part-{worker}.json").write_text(json.dumps(part))
        print("SHARD180",worker,part["games"],counts)
        return

    parts = [json.loads(f.read_text()) for f in sorted(Path("parts").glob("part-*.json"))]
    weights = reduce_workers(parts,signature,initial)
    test = keys[96:104]
    if len(test)!=8 or set(test)&set(train) or json.loads(Path("prior/evaluation175.json").read_text())["test"]!=keys[88:96]:
        raise ValueError("Independent deck panel unavailable")
    counts = {name:sum(p["counts"].get(name,0) for p in parts) for name in ("energy","retreat")}
    if min(counts.values())<=0:
        raise ValueError("No training signal")
    print("MERGE180",len(parts),sum(p["games"] for p in parts),counts,flush=True)
    previous = policy(base,initial,None,Counter(),Counter())
    energy, retreat = Counter(), Counter()
    trial = policy(base,weights,None,energy,retreat)
    rows = []
    for i,(x,y) in enumerate(combinations(test,2)):
        for side,(a,b) in enumerate(((x,y),(y,x))):
            seed = 180000000+i*100+side*40
            runs = [play(a,b,seed,12,agent,base) for agent in (base,previous,trial)]
            rows.extend([s]+[d[s][0] for d in runs] for s in sorted(runs[0]))
    comparisons = []
    for col in (1,2):
        gains = sum(row[col]!="left" and row[3]=="left" for row in rows)
        losses = sum(row[col]=="left" and row[3]!="left" for row in rows)
        metric = paired_metrics(gains,losses,len(rows))
        if not gains+losses:
            metric["ci95_pp"] = None
        comparisons.append(dict(gains=gains,losses=losses,**metric))
    summary = dict(pairs=len(rows),invalid=0,versus_planning=comparisons[0],
        versus_parent=comparisons[1],outcomes=[{k:sum(row[i]==k for row in rows)
        for k in ("left","right","draw")} for i in (1,2,3)],energy_changes=energy["changes"],retreat_changes=retreat["changes"],promoted=False)
    print("RESULT180",json.dumps(summary),flush=True)
    Path("candidate180.json").write_text(json.dumps(dict(weights=weights,initial=initial,
        features=[FEATURES,MOVE],train=train,signature=signature,counts=counts,source=52359185972,
        catalog=e["catalog"],promoted=False)))
    Path("evaluation180.json").write_text(json.dumps(dict(summary=summary,test=test,rows=rows)))


if __name__ == "__main__":
    run(*sys.argv[1:])
