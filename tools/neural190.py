"""Experimental Monte Carlo action values from public boards and final outcomes."""
import hashlib
import json
from collections import Counter
from itertools import combinations
from pathlib import Path
from random import Random
import sys
import numpy as np


def board(p):
    def piece(m):
        return [(m.max_hp-m.damage)/200, len(m.energy)/5, m.card.points/3,
                float(bool(m.status)), max((a.damage for a in m.available_attacks), default=0)/200]
    reserve = sorted((piece(m) for m in p.bench),reverse=True)
    return [p.points/3,len(reserve)/4]+piece(p.active)+sum((reserve+[[0.]*5]*4)[:4],[])


def vector(p,foe,o,kind):
    slot = o[kind]
    target = p.all_in_play()[slot] if slot is not None else None
    return board(p)+board(foe)+[float(kind=="retreat"),float(slot is None),float(slot==0),
        len(target.energy)/5 if target else 0,
        (target.max_hp-target.damage)/200 if target else 0,
        target.card.points/3 if target else 0,
        o["current_damage"]/200,float(o["immediate_ko"]),float(o["survives_worst_visible_reply"]),
        o["incoming_risk"]/200,o["retreat_cost"]/3,o["setup_bonus"]/25]


def predict(x, model):
    w,b,v,c = model
    return 1/(1+np.exp(-np.clip(np.tanh(x@w+b)@v+c,-30,30)))


def fit(rows):
    x = np.array([r[0] for r in rows],dtype=float)
    y = np.array([r[1] for r in rows],dtype=float)
    if not np.isfinite(x).all() or not set(y).issubset({0,.5,1}) or len(set(y))<2:
        raise ValueError("Invalid training data")
    rng = np.random.default_rng(190)
    w = rng.normal(0,.12,(x.shape[1],32))
    b,v,c = np.zeros(32),rng.normal(0,.1,32),np.zeros(1)
    for _ in range(12):
        order = rng.permutation(len(y))
        for start in range(0,len(y),64):
            idx = order[start:start+64]
            h = np.tanh(x[idx]@w+b)
            err = (predict(x[idx],(w,b,v,c))-y[idx])/len(idx)
            dh = np.outer(err,v)*(1-h*h)
            w -= .06*(x[idx].T@dh+.0001*w)
            b -= .06*dh.sum(0)
            v -= .06*(h.T@err+.0001*v)
            c -= .06*err.sum()
    return w,b,v,c


def alternatives(opts, default, kind):
    pool = {default[kind]:default}
    for o in opts:
        if (abs(o["score"]-default["score"])<=30 and
                o["immediate_ko"]==default["immediate_ko"] and
                o["survives_worst_visible_reply"]==default["survives_worst_visible_reply"]):
            pool.setdefault(o[kind],o)
    return list(pool.values())


def pilot(parent, stats, rng=None, model=None):
    class ValuePilot(parent):
        def __init__(self, lines):
            super().__init__(lines)
            self.samples = []

        def final_training_record(self,battle,seat):
            return self.samples

        def pick(self,p,foe,opts,default,kind):
            pool = alternatives(opts,default,kind)
            if len(pool)<2 or not p.active or not foe.active:
                return default
            stats[kind+"_choices"] += 1
            if rng is not None:
                chosen = rng.choice(pool) if rng.random()<.5 else default
                self.samples.append(vector(p,foe,chosen,kind))
            else:
                values = predict(np.array([vector(p,foe,o,kind) for o in pool]),model)
                best = int(values.argmax())
                chosen = pool[best] if values[best]-values[0]>.02 else default
            stats[kind+"_changes"] += int(chosen is not default)
            return chosen

        def _sequence_options(self,p,foe,allow_energy=True,allow_retreat=True):
            opts = super()._sequence_options(p,foe,allow_energy,allow_retreat)
            if not opts or not allow_energy or p.energy_used:
                return opts
            best = self.pick(p,foe,opts,opts[0],"attach")
            return [best]+[o for o in opts if o is not best]

        def _retreat_option(self,battle):
            default = super()._retreat_option(battle)
            p,foe = battle.players[battle.current],battle.players[1-battle.current]
            opts = self.move_options
            current = next((o for o in opts if
                (None if o["retreat"] is None else p.all_in_play()[o["retreat"]]) is default),None)
            if current is None:
                return default
            best = self.pick(p,foe,opts,current,"retreat")
            return None if best["retreat"] is None else p.all_in_play()[best["retreat"]]
    return ValuePilot


def run(path, task):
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
    prior = Path("prior/candidate185.json").read_bytes()
    saved = json.loads(prior)
    initial = saved["weights"]
    if (saved["train"]!=train or saved["features"]!=[FEATURES,MOVE] or
            saved["catalog"]!=hashlib.sha256(raw).hexdigest() or not valid(initial)
            or not valid(saved["initial"])):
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
    if task!="evaluate":
        worker = int(task)
        stats, samples = Counter(), []
        for i,x in enumerate(train):
            seed = 186000000+worker*10000+i*100
            left = pilot(parent,stats,rng=Random(seed+1000000))
            right = policy(base,partner(initial,worker),seed+2000000,Counter(),Counter())
            data = play(x,train[(i+worker+1)%16],seed,32,left,right)
            for s,(outcome,records) in data.items():
                samples.extend([v,{"left":1,"right":0,"draw":.5}[outcome],s] for v in records)
        Path(f"part-{worker}.json").write_text(json.dumps(dict(worker=worker,signature=signature,
            samples=samples,games=512,stats=stats)))
        return

    parts = [json.loads(f.read_text()) for f in sorted(Path("parts").glob("part-*.json"))]
    if (sorted(p["worker"] for p in parts)!=list(range(7)) or
            any(p["signature"]!=signature or p["games"]!=512 or not p["samples"] for p in parts)):
        raise ValueError("Missing or incompatible samples")
    samples = [row for part in parts for row in part["samples"]]
    model = fit(samples)
    test = keys[112:120]
    if len(test)!=8 or set(test)&set(train) or json.loads(Path("prior/evaluation185.json").read_text())["test"]!=keys[104:112]:
        raise ValueError("Invalid test panel")
    print("TRAIN190",3584,len(samples),len(set(r[2] for r in samples)),flush=True)
    Path("replay190.json").write_text(json.dumps(dict(train=train,signature=signature,samples=samples)))
    stats = Counter()
    previous = parent
    trial = pilot(parent,stats,model=model)
    rows = []
    for i,(x,y) in enumerate(combinations(test,2)):
        for side,(a,b) in enumerate(((x,y),(y,x))):
            seed = 190000000+i*100+side*40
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
        for k in ("left","right","draw")} for i in (1,2,3)],decisions=dict(stats),promoted=False)

    print("RESULT190",json.dumps(summary),flush=True)
    Path("candidate190.json").write_text(json.dumps(dict(network=[a.tolist() for a in model],initial=initial,
        features=[FEATURES,MOVE],train=train,signature=signature,samples=len(samples),source=52362024337,
        catalog=saved["catalog"],promoted=False)))
    Path("evaluation190.json").write_text(json.dumps(dict(summary=summary,test=test,rows=rows,shadow=stats)))


if __name__ == "__main__":
    run(*sys.argv[1:])
