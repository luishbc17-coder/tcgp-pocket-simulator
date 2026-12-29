"""Five million new simulations, independent from the production agent."""
from random import Random
from tools.neural190 import pilot
from collections import Counter
from itertools import combinations
import hashlib
import numpy as np
import json
from pathlib import Path
import sys
from math import comb

from tools.scale195 import fine_tune

from tools.dispatch240 import PARENT
from tools.neural190 import alternatives, vector
from tools.schedule260 import schedule, eval_schedule

STOPS=(0,25,50,100,150,190,225)
SCORE={"left":1.,"right":0.,"draw":.5}


def collector(parent,network,seed,epsilon):
    rng=Random(seed)
    class Collector(pilot(parent,Counter(),model=network)):
        def pick(self,p,foe,opts,default,kind):
            options=alternatives(opts,default,kind)
            if len(options)<2 or not p.active or not foe.active:
                return default
            best=super().pick(p,foe,opts,default,kind)
            if rng.random()<epsilon:
                best=rng.choice([o for o in options if o is not best])
            self.samples.append(vector(p,foe,best,kind))
            return best
    return Collector


def network(d):
    model=tuple(np.asarray(a,dtype=float) for a in d["network"])
    if [a.shape for a in model]!=[(66,32),(32,),(32,),(1,)] or not all(np.isfinite(a).all() for a in model):
        raise ValueError("Invalid network")
    return model


def run(path,task):
    from tools.parallel180 import policy, partner
    from tools.parallel185 import valid
    from tools.energy170 import FEATURES, validate
    from tools.mobility175 import MOVE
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
    if len(keys)<328:
        raise ValueError("Missing evaluation decks")
    prior = Path("prior/candidate215.json").read_bytes()
    saved = json.loads(prior)
    initial = saved["initial"]
    if (hashlib.sha256(prior).hexdigest()!=PARENT or saved["games"]!=2000000
            or saved["train"]!=train+keys[144:192]+keys[248:280] or not valid(initial)
            or saved["catalog"]!=hashlib.sha256(raw).hexdigest()):
        raise ValueError("Incompatible checkpoint")
    signature = hashlib.sha256(prior+Path(__file__).read_bytes()+Path('tools/schedule260.py').read_bytes()).hexdigest()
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

    parent = policy(base,initial,None,Counter(),Counter())
    learn=saved["train"]
    test=keys[296:326]
    if len(set(learn))!=96 or set(learn)&set(test):
        raise ValueError("Panel overlap")
    previous=pilot(parent,Counter(),model=network(saved))
    strategic=MODE_AGENTS["strategic"]

    def checkpoint(stop):
        if not stop:
            return saved
        d=json.loads(Path(f"candidate260-{stop}.json").read_text())
        if d["signature"]!=signature or d["additional_games"]!=stop*20000 or d["train"]!=learn:
            raise ValueError("Checkpoint mismatch")
        return d

    if task=="preflight":
        total=0
        for w in (0,25,50,100,150,190):
            i,j,seed=next(iter(schedule(w)))
            data=play(learn[i],learn[j],seed+20000000,16,collector(parent,network(saved),seed,.2),previous)
            total+=sum(len(v) for _,v in data.values())
        if not total:
            raise ValueError("No samples")
        print("Preflight samples",total)
        return

    op,arg=task.split("-")
    worker=int(arg)
    if op=="eval":
        models={k:pilot(parent,Counter(),model=network(checkpoint(k))) for k in STOPS[1:]}
        rows=[]
        for group,i,j,seed in eval_schedule(worker):
            # Rotate intermediate checkpoints; both primary comparisons use every seed.
            agents=[strategic,previous,models[(25,50,100,150,190)[group%5]],
                    models[(25,50,100,150,190)[(group+2)%5]],models[225]]
            runs=[play(test[i],test[j],seed,200,a,strategic) for a in agents]
            for key in sorted(runs[0]):
                rows.append([group,key,"".join(r[key][0][0].upper() for r in runs)])
        Path(f"eval-{worker}.json").write_text(json.dumps(dict(signature=signature,worker=worker,rows=rows)))
        return

    if op=="fit":
        stop=worker
        start=STOPS[STOPS.index(stop)-1]
    elif op=="train":
        start=max(k for k in STOPS if k<=worker)
    else:
        raise ValueError(task)
    current=checkpoint(start)
    model=network(current)
    digest=hashlib.sha256(json.dumps(current,sort_keys=True).encode()).hexdigest()
    if op=="train":
        examples=[]
        scores=[]
        opponent=pilot(parent,Counter(),model=model)
        for n,(i,j,seed) in enumerate(schedule(worker)):
            if start==190:
                i,j=current["hard"][((worker-start)*100+n)%len(current["hard"])]
            left=collector(parent,model,seed+30000000,.35 if start==150 else .10)
            right=opponent
            if start==150:
                right=policy(base,partner(initial,n%7),None,Counter(),Counter())
            data=play(learn[i],learn[j],seed,200,left,right)
            scores.append([i,j,sum(SCORE[o] for o,_ in data.values())])
            for outcome,records in data.values():
                examples.extend(v+[SCORE[outcome]] for v in records)
        if len(scores)!=100 or not examples:
            raise ValueError("Incomplete partition")
        np.savez_compressed(f"part-{worker}.npz",data=np.asarray(examples,dtype=np.float32),
                            worker=worker,signature=signature,parent=digest,scores=scores)
        print("SHARD260",worker,len(examples))
        return

    samples=current.get("new_samples",0)
    tally=Counter()
    counts=Counter()
    for w in range(start,stop):
        with np.load(f"parts/part-{w}.npz",allow_pickle=False) as p:
            if int(p["worker"])!=w or str(p["signature"])!=signature or str(p["parent"])!=digest:
                raise ValueError("Mismatched partition")
            block=p["data"]
            if block.ndim!=2 or block.shape[1]!=67 or not len(block) or p["scores"].shape!=(100,3):
                raise ValueError("Invalid samples")
            for i,j,value in p["scores"]:
                pair=int(i),int(j)
                tally[pair]+=value
                counts[pair]+=200
            samples+=len(block)
            model=fine_tune(block[:,:-1],block[:,-1],model)
    hard=sorted((k for k in tally if tally[k]<counts[k]/2),key=lambda k:tally[k]/counts[k])[:700]
    if stop==190 and not hard:
        raise ValueError("No losing matchups")
    result=dict(network=[a.tolist() for a in model],initial=initial,source=52404739514,
        parent=digest,train=learn,signature=signature,new_samples=samples,hard=hard,
        catalog=saved["catalog"],games=2000000+stop*20000,additional_games=stop*20000,promoted=False)
    network(result)
    Path(f"candidate260-{stop}.json").write_text(json.dumps(result))
    print("FIT260",stop*20000,samples)


if __name__=="__main__":
    run(*sys.argv[1:])
