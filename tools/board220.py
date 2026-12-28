"""Offline prediction only. Do not alter the frozen 215 policy or fit on evaluation games."""
from collections import Counter
from copy import copy
import hashlib
from itertools import combinations
import json
from pathlib import Path
from random import Random
import sys
import numpy as np
from battle_engine import Battle
from tools.neural190 import alternatives, pilot, predict, vector

PARENT = "f296ee10c23b143586a138e75fb0dcdacc8875b76daab226b3f7dc3c4d2b1707"
GROUPS = ("pressure","bench","finish","evolution","cost")


def power(mon, board, defender):
    # Printed damage and energy affordability only, not a legal KO certificate.
    attacks = Battle.available_attacks(mon,board)
    ready = max((a.damage for a in attacks if Battle.can_pay_energy(mon,a,defender)),default=0)
    potential = ready
    for a in attacks:
        if a.damage<=potential:
            continue
        for kind in set(a.cost) | {"colorless"}:
            future = copy(mon)
            future.energy = mon.energy+[kind]
            if Battle.can_pay_energy(future,a,defender):
                potential = a.damage
                break
    return ready,potential


def extras(p,foe,o,turn):
    sides = []
    for owner,enemy in ((p,foe),(foe,p)):
        board = owner.all_in_play()
        (ready,next_damage),*bench = [power(m,board,enemy.active) for m in board]
        hp = max(1,enemy.active.max_hp-enemy.active.damage)
        sides.append(([ready/200,next_damage/200,min(2,next_damage/hp)],
                      [max((v[0] for v in bench),default=0)/200,
                       max((v[1] for v in bench),default=0)/200,
                       sum(v[0]>0 for v in bench)/4],
                      [float(owner.points+enemy.active.card.points>=3),
                       float(not enemy.bench),float(ready>=hp)]))
    pressure,bench,finish = [a+b for a,b in zip(*sides)]
    finish.append(float(o["immediate_ko"] and (finish[0] or finish[1])))
    evolution = [0.,0.,0.]
    for i,m in enumerate(p.all_in_play()):
        boosted = i==0 and m.ability=="boosted_evolution"
        if m.evolved_at==turn or (not boosted and (p.turns_taken<=1 or m.entered_at==turn)):
            continue
        for c in p.hand:
            if (c.kind=="pokemon" and c.stage==m.card.stage+1 and
                    c.evolves_from.casefold()==m.hand_parent()):
                evolution[int(i>0)]=1.
                evolution[2]=max(evolution[2],(c.hp-m.card.hp)/200)
    cost = [float(p.energy_used),float(p.retreated),float(p.supporter_used),
            max(0,len(p.active.energy)-o["retreat_cost"])/5,
            float(o["attach"] is not None and o["retreat"] is not None)]
    return pressure,bench,finish,evolution,cost


def observe(previous):
    class Observer(previous):
        def pick(self,p,foe,opts,default,kind):
            chosen = super().pick(p,foe,opts,default,kind)
            if p.active and foe.active and len(alternatives(opts,default,kind))>=2:
                groups = extras(p,foe,chosen,self._context_battle.turn)
                self.samples.append(vector(p,foe,chosen,kind)+sum(groups,[]))
            return chosen
    return Observer


def partition(keys,train,worker):
    if not 0<=worker<10 or len(keys)<312 or len(train)!=96:
        raise ValueError("Wrong partition")
    test = keys[296:312]
    if set(test)&set(train) or len(set(test+train))!=112:
        raise ValueError("Overlapping panels")
    if worker<8:
        return train[worker::8],32
    return test[(worker-8)*8:(worker-7)*8],100


def run(path,task):
    from tools.parallel180 import policy, partner
    from tools.parallel185 import valid
    from tools.energy170 import FEATURES, validate
    from tools.mobility175 import MOVE
    from tools.prospective68 import eligible_decks, audit_registered_decks
    from gameplay_catalog import compile_deck, evolution_line_map
    from batch_runner import MODE_AGENTS, run_technical_batch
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
    prior = Path("prior/candidate215.json").read_bytes()
    saved = json.loads(prior)
    initial = saved["initial"]
    if (hashlib.sha256(prior).hexdigest()!=PARENT or saved["games"]!=2000000
            or saved["train"]!=train+keys[144:192]+keys[248:280] or not valid(initial)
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
    learn = saved["train"]
    if len(set(learn))!=96 or set(learn)&set(keys[112:144]+keys[192:248]+keys[280:296]):
        raise ValueError("Invalid partition")
    previous = pilot(parent,Counter(),model=model)
    worker=int(task)
    decks,games=partition(keys,learn,worker)
    watcher=observe(previous)
    samples=[]
    for i,(x,y) in enumerate(combinations(decks,2)):
        for side,(a,b) in enumerate(((x,y),(y,x))):
            seed=240000000+worker*100000+i*1000+side*200
            result=play(a,b,seed,games,watcher,base)
            for key,(outcome,records) in sorted(result.items()):
                if records:
                    # One observation per eligible game avoids overweighting long games.
                    state=Random(key+10000000).choice(records)
                    samples.append([i,key,{"left":1,"right":0,"draw":.5}[outcome]]+state)
    data=np.asarray(samples,dtype=float)
    if data.ndim!=2 or data.shape[1]!=96 or not np.isfinite(data).all():
        raise ValueError(("Bad observations",data.shape))
    np.savez_compressed(f"board-{worker}.npz",data=data,signature=signature,worker=worker)
    print("OBS220",worker,len(samples))


def score(train,test,cols):
    # Same regularization and samples for all representations.
    x,y=train[:,cols],train[:,2]
    avg=x.mean(axis=0)
    scale=np.maximum(.05,x.std(axis=0))
    z=(x-avg)/scale
    weights=np.linalg.solve(z.T@z+100*np.eye(z.shape[1]),z.T@(y-y.mean()))
    return np.clip(y.mean()+((test[:,cols]-avg)/scale)@weights,0,1)


def audit():
    prior=Path("prior/candidate215.json").read_bytes()
    if hashlib.sha256(prior).hexdigest()!=PARENT:
        raise ValueError("Wrong checkpoint")
    network=tuple(np.asarray(a) for a in json.loads(prior)["network"])
    signature=hashlib.sha256(prior+Path(__file__).read_bytes()).hexdigest()
    parts=[]
    for i in range(10):
        with np.load(f"parts/board-{i}.npz",allow_pickle=False) as p:
            if int(p["worker"])!=i or str(p["signature"])!=signature:
                raise ValueError("Wrong shard")
            data=p["data"]
            parts.append(np.column_stack([data,predict(data[:,3:69],network).reshape(-1)]))
    train=np.concatenate(parts[:8])
    base=list(range(3,69))+[96]
    full=list(range(3,97))
    groups=np.split(np.arange(69,96),[6,12,19,22])
    report=[]
    for test in parts[8:]:
        def errors(cols):
            return (score(train,test,cols)-test[:,2])**2
        before,after=errors(base),errors(full)
        delta=before-after
        costs={name:float((errors([c for c in full if c not in group])-after).mean())
               for name,group in zip(GROUPS,groups)}
        # Resample whole matchups in both directions together.
        blocks=np.array([[delta[test[:,0]==i].sum(),sum(test[:,0]==i)] for i in range(28)])
        draws=blocks[np.random.default_rng(220).integers(0,28,(10000,28))].sum(axis=1)
        ci=np.quantile(draws[:,0]/draws[:,1],[.025,.975])
        result=dict(train=len(train),eligible=len(test),games=5600,
                    baseline=float(before.mean()),extended=float(after.mean()),
                    improvement=float(delta.mean()),interval=ci.tolist(),drop_group=costs)
        print("RESULT220",json.dumps(result))
        report.append(result)
    Path("board220.json").write_text(json.dumps(report))


if __name__=="__main__":
    if sys.argv[1]=="audit":
        audit()
    else:
        run(*sys.argv[1:])
