"""Fixed 700k training set. Evaluation reports are never inputs to training."""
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

def schedule(worker):
    if not 0 <= worker < 35:
        raise ValueError("Bad partition")
    for i in range(100):
        a = (worker*100+i)%64
        b = (a+1+(worker*11+i//64)%63)%64
        yield a,b,192000000+worker*20000+i*200


def fine_tune(x,y,network):
    if not np.isfinite(x).all() or not np.isin(y,[0,.5,1]).all():
        raise ValueError("Bad training values")
    rng = np.random.default_rng(195)
    w,b,v,c = [a.astype(np.float32,copy=True) for a in network]
    for _ in range(3):
        order = rng.permutation(len(y))
        for start in range(0,len(y),512):
            idx = order[start:start+512]
            batch = x[idx]
            h = np.tanh(batch@w+b)
            err = (1/(1+np.exp(-np.clip(h@v+c,-30,30)))-y[idx])/len(idx)
            dh = np.outer(err,v)*(1-h*h)
            w -= .015*(batch.T@dh+.0001*w)
            b -= .015*dh.sum(0)
            v -= .015*(h.T@err+.0001*v)
            c -= .015*err.sum()
    if not all(np.isfinite(a).all() for a in (w,b,v,c)):
        raise ValueError("Non-finite model")
    return w,b,v,c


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
    prior = Path("prior/candidate190.json").read_bytes()
    saved = json.loads(prior)
    initial = saved["initial"]
    if (saved["train"]!=train or saved["features"]!=[FEATURES,MOVE] or
            saved["catalog"]!=hashlib.sha256(raw).hexdigest() or not valid(initial)
            or saved["source"]!=52362024337):
        raise ValueError("Incompatible checkpoint")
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

    parent = policy(base,initial,None,Counter(),Counter())
    model = tuple(np.asarray(a,dtype=float) for a in saved["network"])
    if [a.shape for a in model]!=[(66,32),(32,),(32,),(1,)] or not all(np.isfinite(a).all() for a in model):
        raise ValueError("Invalid network")
    learn = train+keys[144:192]
    if len(set(learn))!=64 or set(learn)&set(keys[112:144]):
        raise ValueError("Invalid partition")
    if task.isdigit():
        worker = int(task)
        examples, results = [], Counter()
        for i,j,seed in schedule(worker):
            left = pilot(parent,Counter(),rng=Random(seed+1000000))
            right = policy(base,partner(initial,worker%7),seed+2000000,Counter(),Counter())
            data = play(learn[i],learn[j],seed,200,left,right)
            for outcome,records in data.values():
                results[outcome]+=1
                for v in records:
                    examples.append(v+[{"left":1.,"right":0.,"draw":.5}[outcome]])
        if sum(results.values())!=20000 or not examples:
            raise ValueError("Incomplete partition")
        np.savez_compressed(f"part-{worker}.npz",data=np.asarray(examples,dtype=np.float32),
                            worker=worker,signature=signature,games=sum(results.values()))
        print("SHARD195",worker,sum(results.values()),len(examples))
        return

    if task=="fit":
        blocks = []
        for worker in range(35):
            with np.load(f"parts/part-{worker}.npz",allow_pickle=False) as p:
                if (int(p["worker"])!=worker or int(p["games"])!=20000
                        or str(p["signature"])!=signature):
                    raise ValueError("Mismatched partition")
                block=p["data"]
                if block.ndim!=2 or block.shape[1]!=67 or not len(block):
                    raise ValueError("Invalid sample format")
                blocks.append(block)
        data = np.concatenate(blocks)
        del blocks
        net = fine_tune(data[:,:-1],data[:,-1],model)
        print("FIT195",700000,len(data),flush=True)
        Path("candidate195.json").write_text(json.dumps(dict(network=[a.tolist() for a in net],
            initial=initial,source=52375231201,train=learn,signature=signature,samples=len(data),
            catalog=saved["catalog"],games=700000,promoted=False)))
        return

    if task not in ("fresh","historical"):
        raise ValueError("Unknown panel")
    candidate = json.loads(Path("candidate195.json").read_text())
    if candidate["signature"]!=signature or candidate["train"]!=learn:
        raise ValueError("Incompatible candidate")
    historical = task=="historical"
    test = keys[120:128] if historical else keys[128:136]
    if set(test)&set(learn) or len(test)!=8:
        raise ValueError("Panel overlap")
    previous = pilot(parent,Counter(),model=model)
    stats = Counter()
    trial = pilot(parent,stats,model=tuple(np.asarray(a) for a in candidate["network"]))
    rows = []
    for i,(x,y) in enumerate(combinations(test,2)):
        for side,(a,b) in enumerate(((x,y),(y,x))):
            seed = (191000000 if historical else 195000000)+i*1000+side*200
            runs = [play(a,b,seed,100,agent,base) for agent in (base,previous,trial)]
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
        for k in ("left","right","draw")} for i in (1,2,3)],decisions=dict(stats),promoted=False)

    for col,metric in enumerate(comparisons,1):
        margins = [sum(int(r[3]=="left")-int(r[col]=="left") for r in rows[i:i+200])
                   for i in range(0,len(rows),200)]
        n = metric["discordant"]
        metric.update(exact_p=min(1.,2*sum(comb(n,i) for i in range(min(metric["gains"],metric["losses"])+1))/2**n),
            improved=sum(m>0 for m in margins),regressed=sum(m<0 for m in margins),
            worst_pp=min(margins)/2,without_best=sum(margins)-max(margins))
        metric["margins_pp"] = [m/2 for m in margins]
        metric["new_draws"] = sum(r[col]!="draw" and r[3]=="draw" for r in rows)
        metric["lost_draws"] = sum(r[col]=="draw" and r[3]!="draw" for r in rows)
    print("RESULT195",task,json.dumps(summary))
    Path(f"{task}195.json").write_text(json.dumps(dict(summary=summary,rows=rows,test=test,
        checkpoint=hashlib.sha256(Path("candidate195.json").read_bytes()).hexdigest())))


if __name__=="__main__":
    run(*sys.argv[1:])
