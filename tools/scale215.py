"""Extend frozen 195 with 1.3M new games. Evaluation reports are never inputs to training."""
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

PARENT = "096a16eec4e606988e59682a71d703f0dc5b5f2294a1f351d0b3a5c5c31cf74c"


def schedule(worker):
    if not 0 <= worker < 65:
        raise ValueError("Bad partition")
    for i in range(100):
        n = worker*100+i
        a = n%96
        # Cycle opponents by round. Include mirror games to practice equal-deck play.
        b = a if (n//96)%10==0 else (a+1+(n//96*17)%95)%96
        yield a,b,220000000+n*200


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
    if len(keys)<296:
        raise ValueError("Missing evaluation decks")
    prior = Path("prior/candidate195.json").read_bytes()
    saved = json.loads(prior)
    initial = saved["initial"]
    if (hashlib.sha256(prior).hexdigest()!=PARENT or saved["games"]!=700000
            or saved["train"]!=train+keys[144:192] or not valid(initial)
            or saved["catalog"]!=hashlib.sha256(raw).hexdigest()):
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
    learn = saved["train"]+keys[248:280]
    if len(set(learn))!=96 or set(learn)&set(keys[112:144]+keys[192:248]+keys[280:296]):
        raise ValueError("Invalid partition")
    previous = pilot(parent,Counter(),model=model)
    if task=="preflight":
        examples = 0
        for index in (0,1,9,32,47,64):
            i,j,seed = list(schedule(index))[index%100]
            sample = play(learn[i],learn[j],seed+6000000,16,
                          pilot(parent,Counter(),rng=Random(seed)),previous)
            for _,records in sample.values():
                if any(len(v)!=66 or not np.isfinite(v).all() for v in records):
                    raise ValueError("Invalid examples")
                examples += len(records)
        if not examples:
            raise ValueError("Missing training examples across all six fixtures")
        print("PREFLIGHT215",examples)
        return
    if task.isdigit():
        worker = int(task)
        examples, results = [], Counter()
        for i,j,seed in schedule(worker):
            left = pilot(parent,Counter(),rng=Random(seed+3000000))
            right = (previous if worker%9==7 else MODE_AGENTS["strategic"] if worker%9==8
                     else policy(base,partner(initial,worker%9),seed+5000000,Counter(),Counter()))
            data = play(learn[i],learn[j],seed,200,left,right)
            for outcome,records in data.values():
                results[outcome]+=1
                for v in records:
                    examples.append(v+[{"left":1.,"right":0.,"draw":.5}[outcome]])
        if sum(results.values())!=20000 or not examples:
            raise ValueError("Incomplete partition")
        np.savez_compressed(f"part-{worker}.npz",data=np.asarray(examples,dtype=np.float32),
                            worker=worker,signature=signature,games=sum(results.values()))
        print("SHARD215",worker,sum(results.values()),len(examples))
        return

    if task=="fit":
        blocks = []
        for worker in range(65):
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
        print("FIT215",1300000,len(data),flush=True)
        Path("candidate215.json").write_text(json.dumps(dict(network=[a.tolist() for a in net],
            initial=initial,source=52377587949,parent=PARENT,train=learn,signature=signature,samples=len(data),
            catalog=saved["catalog"],games=2000000,additional_games=1300000,promoted=False)))
        return

    if task not in ("fresh","replica","mirror"):
        raise ValueError("Unknown panel")
    candidate = json.loads(Path("candidate215.json").read_text())
    if candidate["signature"]!=signature or candidate["train"]!=learn:
        raise ValueError("Incompatible candidate")
    test = {"fresh":keys[280:288],"replica":keys[288:296],"mirror":keys[200:248]}[task]
    if set(test)&set(learn) or len(test)!=(48 if task=="mirror" else 8):
        raise ValueError("Panel overlap")
    previous = pilot(parent,Counter(),model=model)
    stats = Counter()
    trial = pilot(parent,stats,model=tuple(np.asarray(a) for a in candidate["network"]))
    rows = []
    if task=="mirror":
        by_deck = []
        for i,key in enumerate(test):
            seed = 230000000+i*1000
            runs = [play(key,key,seed,100,agent,MODE_AGENTS["strategic"]) for agent in (previous,trial)]
            by_deck.append([dict(Counter(o for o,_ in data.values())) for data in runs])
            rows.extend([s]+[d[s][0] for d in runs] for s in sorted(runs[0]))
        summary = dict(wins=[sum(r[i]=="left" for r in rows) for i in (1,2)],
                       draws=[sum(r[i]=="draw" for r in rows) for i in (1,2)],
                       worse=sum(a.get("left",0)>b.get("left",0) for a,b in by_deck))
        print("RESULT215",task,json.dumps(summary))
        Path("mirror215.json").write_text(json.dumps(dict(test=test,rows=rows,by_deck=by_deck,summary=summary)))
        return
    for i,(x,y) in enumerate(combinations(test,2)):
        for side,(a,b) in enumerate(((x,y),(y,x))):
            seed = (231000000 if task=="fresh" else 232000000)+i*1000+side*200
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
    print("RESULT215",task,json.dumps(summary))
    Path(f"{task}215.json").write_text(json.dumps(dict(summary=summary,rows=rows,test=test,
        checkpoint=hashlib.sha256(Path("candidate215.json").read_bytes()).hexdigest())))


if __name__=="__main__":
    run(*sys.argv[1:])
