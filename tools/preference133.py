"""One prospective beam proposal per game. Reproduce from seed in each arm."""
import hashlib
import json
import sys
from pathlib import Path
from time import perf_counter
from itertools import combinations
import numpy as np
from batch_runner import MODE_AGENTS, run_technical_batch
from gameplay_catalog import compile_deck, evolution_line_map
from tools.preference128 import policy, compare
from position_value import fit, predict
from tools.prospective68 import eligible_decks, audit_registered_decks


def split(catalog):
    pool = {}
    decks = eligible_decks()
    for name, info in audit_registered_decks(catalog, 12, diverse=True)["decks"].items():
        if info["eligible"]:
            pool.setdefault(info["signature"], decks[name])
    keys = sorted(pool, key=lambda s: hashlib.sha256(s.encode()).digest())
    if len(keys) < 48:
        raise ValueError("Need 48 distinct validated lists")
    return [[pool[k] for k in keys[i:j]] for i,j in ((0,16),(16,22),(40,48))]




def merge(rows, incoming):
    seen = {}
    for seed,x,d,used in [*rows,*incoming]:
        if (type(seed) is not int or seed//1000000 not in (124,129)
                or (seed%1000000)//1000 >= 16 or seed%1000 >= 200
                or len(x)!=16 or not np.isfinite(x).all() or used is not True
                or type(d) is not int or d not in (-1,0,1)):
            raise ValueError("Invalid training record")
        item = [seed,x,d,used]
        if seen.setdefault(seed,item)!=item:
            raise ValueError("Conflicting seed")
    return [seen[k] for k in sorted(seen)]


def train_model(records,calibration):
    informative = [(x,d>0) for _,x,d,_ in records if d]
    positives = sum(y for _,y in informative)
    if min(positives,len(informative)-positives)<12 or not calibration:
        raise ValueError("Insufficient examples")
    weights = fit(np.array([x for x,y in informative]),np.array([y for x,y in informative],float),
                  np.ones(len(informative)))
    weights.setflags(write=False)
    predictions = predict(np.array([x for _,x,_,_ in calibration]),weights)
    gains = {t:sum(row[2] for row,p in zip(calibration,predictions) if p>=t)
             for t in (.4,.5,.6,.7)}
    return weights,max(gains,key=lambda t:(gains[t],-abs(t-.5)))


def replay(base,beam,weights,cutoff):
    result = dict(base)
    for seed,x,d,used in compare(base,beam):
        if len(beam[seed][1])!=1 or not used or base[seed][1][0][2]:
            raise ValueError("Expected single intervention")
        if predict(np.asarray([x]),weights)[0]>=cutoff:
            result[seed]=beam[seed]
    return result


def run(path,mode):
    raw = Path(path).read_bytes()
    catalog = json.loads(raw)
    lines = evolution_line_map(catalog)
    train,cal,test = split(catalog)
    reference = MODE_AGENTS[mode]
    base = policy(reference,"base")
    beam = policy(reference,"beam")

    def play(a,b,seed,n,agent):
        left, ea = compile_deck(a["cards"],catalog)
        right, eb = compile_deck(b["cards"],catalog)
        if ea or eb:
            raise ValueError("Invalid lists")
        samples = {}
        start = perf_counter()
        result = run_technical_batch(left,right,energy_left=tuple(a["energy_types"]),
            energy_right=tuple(b["energy_types"]),left_payload=a,right_payload=b,
            games=n,seed=seed,line_map=lines,keep_replay=False,collect_details=False,
            agent_modes=(mode,mode),agent_factories=(agent,reference),
            policy_ids=(agent.__name__,mode),
            experience_sink=lambda s,i,o,r: samples.update({s:(o,r)}))
        elapsed = perf_counter()-start
        if result["failed"] or result["completed"]!=n or set(samples)!=set(range(seed,seed+n)):
            raise RuntimeError(result["errors"][:2])
        return samples,elapsed


    def collect(decks,offset,n):
        rows = []
        for i,a in enumerate(decks):
            b = decks[(i+1)%len(decks)]
            args = a,b,offset+1000*i,n
            rows.extend(compare(play(*args,base)[0],play(*args,beam)[0]))
        return rows

    file = Path("memory/preference_v1") / (mode+".json")
    memory = json.loads(file.read_text())
    if (memory["version"]!=1 or memory["mode"]!=mode or
            memory["decks"]!=[d["signature"] for d in train]):
        raise ValueError("Incompatible memory")
    previous = merge(memory["training"],[])
    fresh = collect(train,129000000,200)
    training = merge(previous,fresh)
    memory.update(training=training,cycle=133)
    Path("memory133.json").write_text(json.dumps(memory))
    calibration = collect(cal,131000000,160)
    old,limit = train_model(previous,calibration)
    weights,cutoff = train_model(training,calibration)
    print("TRAIN133",mode,len(previous),len(training),sum(bool(d) for _,_,d,_ in training),flush=True)
    learned = policy(reference,"learned",weights,cutoff)
    rows = []
    for i,(a,b) in enumerate(combinations(test,2)):
        for side in (0,1):
            l,r = (a,b) if not side else (b,a)
            seed = 133000000 + 1000*i + 200*side
            arms = [base,beam,learned]
            k = (i+side)%3
            results = {agent:play(l,r,seed,100,agent) for agent in arms[k:]+arms[:k]}
            row = dict(left=l["slug"],right=r["slug"],seed=seed,
                       wins=sum(o=="left" for o,_ in results[base][0].values()))
            baseline,full = results[base][0],results[beam][0]
            simulated = replay(baseline,full,weights,cutoff)
            if any(simulated[k][0]!=results[learned][0][k][0] for k in simulated):
                raise ValueError("Replay disagrees with live policy")
            results["old"] = (replay(baseline,full,old,limit),0)
            for name,agent in (("beam",beam),("old","old"),("learned",learned)):
                pairs = list(compare(results[base][0],results[agent][0]))
                row[name] = dict(proposals=len(pairs),used=sum(v for _,_,_,v in pairs),
                    gains=[s for s,_,d,_ in pairs if d>0],losses=[s for s,_,d,_ in pairs if d<0],
                    delta=sum(d for _,_,d,_ in pairs))
            rows.append(row)
    summary = dict(mode=mode,cutoff=cutoff,old_cutoff=limit,base=sum(r["wins"] for r in rows),
                   games_per_arm=len(rows)*100,promoted=False)
    for name in ("beam","old","learned"):
        data = [r[name] for r in rows]
        summary[name] = dict(proposals=sum(d["proposals"] for d in data),
            used=sum(d["used"] for d in data),gains=sum(len(d["gains"]) for d in data),
            losses=sum(len(d["losses"]) for d in data),
            regressions=sum(data[i]["delta"]+data[i+1]["delta"]<0 for i in range(0,len(data),2)))
    print("RESULT133",json.dumps(summary))
    Path("preference133.json").write_text(json.dumps(dict(summary=summary,rows=rows,
        weights=weights.tolist(),training=training,calibration=calibration,
        signatures=[[d["signature"] for d in g] for g in (train,cal,test)])))


if __name__ == "__main__":
    run(*sys.argv[1:])
