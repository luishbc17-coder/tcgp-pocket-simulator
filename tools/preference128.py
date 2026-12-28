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
from training_agent import public_state
from position_value import features, fit, predict
from tools.prospective68 import (fork_position, search_turn, search_depth, enact,
    enumerate_direct_mobility, forecast, future_value, eligible_decks, audit_registered_decks)


def split(catalog):
    pool = {}
    decks = eligible_decks()
    for name, info in audit_registered_decks(catalog, 12, diverse=True)["decks"].items():
        if info["eligible"]:
            pool.setdefault(info["signature"], decks[name])
    keys = sorted(pool, key=lambda s: hashlib.sha256(s.encode()).digest())
    if len(keys) < 40:
        raise ValueError("Need 40 distinct validated lists")
    return [[pool[k] for k in keys[i:j]] for i,j in ((0,16),(16,22),(32,40))]



def vector(b, child):
    x = np.array(features(public_state(b)),float)
    y = np.array(features(public_state(child)),float)
    return [1., forecast(b),forecast(child),future_value(child)-future_value(b),
            x[2],x[3],x[8],x[9],x[11],*(y[8:15]-x[8:15])]


def policy(ref, mode, weights=None, threshold=.5):
    class Pilot(ref):
        def __init__(self, lines):
            super().__init__(lines)
            self.training_records = []
            self.attempted = False

        def _after_setup(self,b):
            p = b.players[b.current]
            if (not self.attempted and not b.finished and p.active and p.bench
                    and not p.retreated and p.active.can_retreat
                    and b.players[1-b.current].active and len(enumerate_direct_mobility(b))>1):
                self.attempted = True
                line = search_turn(b,fast=True,predictive=True,depth=search_depth(b))
                if any(m[0]=="retreat" for m in line):
                    child = fork_position(b)
                    for m in line:
                        enact(child,m)
                    if child.rng.getstate()!=b.rng.getstate():
                        raise ValueError("RNG changed")
                    x = vector(b,child)
                    checkpoint = hashlib.sha256(repr((b.current, b.turn, public_state(b),
                        b.rng.getstate(),line,x)).encode()).hexdigest()
                    use = mode=="beam" or (mode=="learned" and
                        predict(np.asarray([x]),weights)[0]>=threshold)
                    self.training_records.append((checkpoint,x,bool(use)))
                    if use:
                        for m in line:
                            enact(b,m)
            return super()._after_setup(b)
    return Pilot


def compare(base,trial):
    if base.keys()!=trial.keys():
        raise ValueError("Unpaired seeds")
    for seed,(o,a) in base.items():
        new,b = trial[seed]
        if [d[0] for d in a]!=[d[0] for d in b]:
            raise ValueError("Checkpoint mismatch")
        if not (b and b[0][2]) and new!=o:
            raise ValueError("Unexplained divergence")
        if a:
            yield seed,a[0][1],int(new=="left")-int(o=="left"),b[0][2]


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

    training = collect(train,124000000,200)
    informative = [(x,d>0) for _,x,d,_ in training if d]
    positives = sum(y for _,y in informative)
    enough = min(positives,len(informative)-positives)>=12
    print("TRAIN128",mode,len(training),len(informative),positives,flush=True)
    if not enough:
        raise ValueError("Fewer than twelve examples per class")
    weights = fit(np.array([x for x,y in informative]),np.array([y for x,y in informative],float),
                  np.ones(len(informative)))
    weights.setflags(write=False)
    calibration = collect(cal,125000000,160)
    if not calibration:
        raise ValueError("No calibration decisions")
    predictions = predict(np.array([x for _,x,_,_ in calibration]),weights)
    gains = {t:sum(row[2] for row,p in zip(calibration,predictions) if p>=t)
             for t in (.4,.5,.6,.7)}
    cutoff = max(gains,key=lambda t:(gains[t],-abs(t-.5)))
    learned = policy(reference,"learned",weights,cutoff)
    rows = []
    for i,(a,b) in enumerate(combinations(test,2)):
        for side in (0,1):
            l,r = (a,b) if not side else (b,a)
            seed = 128000000 + 1000*i + 200*side
            arms = [base,beam,learned]
            k = (i+side)%3
            results = {agent:play(l,r,seed,100,agent) for agent in arms[k:]+arms[:k]}
            row = dict(left=l["slug"],right=r["slug"],seed=seed,
                       wins=sum(o=="left" for o,_ in results[base][0].values()))
            for name,agent in (("beam",beam),("learned",learned)):
                pairs = list(compare(results[base][0],results[agent][0]))
                row[name] = dict(proposals=len(pairs),used=sum(v for _,_,_,v in pairs),
                    gains=[s for s,_,d,_ in pairs if d>0],losses=[s for s,_,d,_ in pairs if d<0],
                    delta=sum(d for _,_,d,_ in pairs))
            rows.append(row)
    summary = dict(mode=mode,cutoff=cutoff,calibration=gains,base=sum(r["wins"] for r in rows),
                   games_per_arm=len(rows)*100,promoted=False)
    for name in ("beam","learned"):
        data = [r[name] for r in rows]
        summary[name] = dict(proposals=sum(d["proposals"] for d in data),
            used=sum(d["used"] for d in data),gains=sum(len(d["gains"]) for d in data),
            losses=sum(len(d["losses"]) for d in data),
            regressions=sum(data[i]["delta"]+data[i+1]["delta"]<0 for i in range(0,len(data),2)))
    print("RESULT128",json.dumps(summary))
    Path("preference128.json").write_text(json.dumps(dict(summary=summary,rows=rows,
        weights=weights.tolist(),training=training,calibration=calibration,
        signatures=[[d["signature"] for d in g] for g in (train,cal,test)])))


if __name__ == "__main__":
    run(*sys.argv[1:])
