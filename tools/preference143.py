"""One prospective beam proposal per game. Reproduce from seed in each arm."""
from collections import Counter, defaultdict
from tools.preference133 import merge, replay
import hashlib
import math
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
    if len(keys) < 64:
        raise ValueError("Need 64 distinct validated lists")
    return [[pool[k] for k in keys[i:j]] for i,j in ((0,16),(16,22),(56,64))]





def family(cards):
    mons = [c for c in cards if c.kind=="pokemon"]
    high = max(c.points for c in mons)
    return tuple(sorted({c.name.casefold() for c in mons if c.points==high}))


def alternatives(records, families, calibration):
    useful = [(s,x,d) for s,x,d,_ in records if d]
    labels = defaultdict(set)
    for _,x,d in useful:
        labels[tuple(x)].add(d)
    lists = [(s%1000000)//1000 for s,_,_ in useful]
    groups = [families[i] for i in lists]
    vectors = [tuple(x) for _,x,_ in useful]
    audit = dict(useful=len(useful), distinct=len(labels),
                 conflicts=sum(len(v)>1 for v in labels.values()),
                 affected=sum(len(labels[x])>1 for x in vectors),
                 list_counts=dict(Counter(lists)), families=families)
    models, scores = {}, {}
    x = np.asarray(vectors)
    y = np.array([d>0 for _,_,d in useful],float)
    if min(y.sum(),len(y)-y.sum())<12 or not calibration:
        raise ValueError("Insufficient evidence")
    for name,keys in (("uniform",[0]*len(x)),("list",lists),("family",groups),("vector",vectors)):
        freq = Counter(keys)
        q = np.array([1/freq[k]**.5 for k in keys])
        w = fit(x,y,q)
        probs = predict(np.asarray([r[1] for r in calibration]),w)
        net = {t:sum(r[2] for r,p in zip(calibration,probs) if p>=t) for t in (.4,.5,.6,.7)}
        t = max(net,key=lambda k:(net[k],-abs(k-.5)))
        models[name] = w,t
        scores[name] = net[t]
    return models, max(scores,key=scores.get), scores, audit


def paired_metrics(gains, losses, n):
    if n < 2 or min(gains, losses) < 0 or gains + losses > n:
        raise ValueError('Invalid paired counts')
    delta = (gains - losses) / n
    se = math.sqrt(max(0., (gains + losses - n * delta**2) / (n * (n - 1))))
    return dict(delta_pp=100*delta, ci95_pp=[100*(delta-1.96*se), 100*(delta+1.96*se)],
                discordant=gains+losses, method='paired normal approximation; conditional on tested matchups')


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

    file = Path("memory/cycle133") / (mode+".json")
    memory = json.loads(file.read_text())
    if (memory["version"]!=1 or memory["mode"]!=mode or
            memory["decks"]!=[d["signature"] for d in train]):
        raise ValueError("Incompatible memory")
    records = merge(memory["training"],[])
    if memory["cycle"]!=133 or len(records)!=dict(planning=1044,strategic=1257)[mode]:
        raise ValueError("Invalid frozen history")
    if len({d["signature"] for d in train+cal+test}) != len(train+cal+test):
        raise ValueError("Overlapping deck cohorts")
    weights,cutoff = np.array(memory["frozen"]), memory["cutoff"]
    weights.setflags(write=False)
    models,chosen,scores,audit = {"frozen": (weights,cutoff)}, "frozen", {}, {"no_refit": True}
    learned = policy(reference,"learned",weights,cutoff)
    rows = []
    for i,(a,b) in enumerate(combinations(test,2)):
        for side in (0,1):
            l,r = (a,b) if not side else (b,a)
            seed = 143000000 + 1000*i + 200*side
            arms = [base,beam,learned]
            k = (i+side)%3
            results = {agent:play(l,r,seed,100,agent) for agent in arms[k:]+arms[:k]}
            row = dict(left=l["slug"],right=r["slug"],seed=seed,
                       wins=sum(o=="left" for o,_ in results[base][0].values()),
                       seconds={agent.__name__ + str(k): results[agent][1] for k,agent in enumerate(arms)})
            baseline,full = results[base][0],results[beam][0]
            simulated = replay(baseline,full,weights,cutoff)
            if any(simulated[k]!=results[learned][0][k] for k in simulated):
                raise ValueError("Replay disagrees with live policy")
            for name,(w,t) in models.items():
                results[name] = (replay(baseline,full,w,t),0)
            for name,agent in [("beam",beam),("live",learned)]+[(key,key) for key in models]:
                pairs = list(compare(results[base][0],results[agent][0]))
                row[name] = dict(proposals=len(pairs),used=sum(v for _,_,_,v in pairs),
                    gains=[s for s,_,d,_ in pairs if d>0],losses=[s for s,_,d,_ in pairs if d<0],
                    delta=sum(d for _,_,d,_ in pairs))
            rows.append(row)
    summary = dict(mode=mode,cutoff=cutoff,chosen=chosen,calibration=scores,base=sum(r["wins"] for r in rows),
                   games_per_arm=len(rows)*100,promoted=False)
    for name in ["beam","live",*models]:
        data = [r[name] for r in rows]
        summary[name] = dict(proposals=sum(d["proposals"] for d in data),
            used=sum(d["used"] for d in data),gains=sum(len(d["gains"]) for d in data),
            losses=sum(len(d["losses"]) for d in data),
            regressions=sum(data[i]["delta"]+data[i+1]["delta"]<0 for i in range(0,len(data),2)))
        summary[name].update(paired_metrics(summary[name]["gains"], summary[name]["losses"], summary["games_per_arm"]))
    print("RESULT143",json.dumps(summary))
    Path("preference143.json").write_text(json.dumps(dict(summary=summary,rows=rows,
        weights=weights.tolist(),audit=audit,models={k:[w.tolist(),t] for k,(w,t) in models.items()},
        signatures=[[d["signature"] for d in g] for g in (train,cal,test)])))


if __name__ == "__main__":
    run(*sys.argv[1:])
