"""Frozen energy checkpoint + experimental direct retreat policy."""
import hashlib
import json
import math
from pathlib import Path
from random import Random
import sys
from tools.energy170 import FEATURES, learner, update, validate

MOVE = ["bias","damage_delta","risk_delta","cost","attack_delta"]


def decide(stay, move, threshold, weights, rng):
    # Exclude tactical changes and major disparities. Zero residual follows planning.
    if any(stay[k]!=move[k] for k in ("immediate_ko","survives_worst_visible_reply")):
        return None, None
    margin = move["score"]-stay["score"]-threshold
    if abs(margin)>24:
        return None, None
    x = [1,(move["current_damage"]-stay["current_damage"])/150,
         (stay["incoming_risk"]-move["incoming_risk"])/150,move["retreat_cost"]/3,
         int(move["attack"] is not None)-int(stay["attack"] is not None)]
    x = [min(1,max(-1,v)) for v in x]
    z = margin/12 + sum(a*b for a,b in zip(weights,x))
    if rng is None:
        return z>=0, None
    prob = 1/(1+math.exp(-z))
    take = rng.random()<prob
    return take, [(int(take)-prob)*v for v in x]


def mobility(frozen, weights, rng, counts):
    class RetreatPilot(frozen):
        def _sequence_options(self,p,foe,allow_energy=True,allow_retreat=True):
            opts = super()._sequence_options(p,foe,allow_energy,allow_retreat)
            if not allow_energy and allow_retreat:
                self.move_options = opts
            return opts

        def _retreat_option(self,battle):
            self.move_options = []
            default = super()._retreat_option(battle)
            p = battle.players[battle.current]
            stay = next((o for o in self.move_options if o["retreat"] is None),None)
            move = next((o for o in self.move_options if o["retreat"] is not None),None)
            if stay is None or move is None:
                return default
            dest = p.all_in_play()[move["retreat"]]
            if default is not None and default is not dest:
                return default
            take, grad = decide(stay,move,self.RETREAT_MIN_GAIN,weights,rng)
            if take is None:
                return default
            counts["eligible"] += 1
            if grad is not None:
                self.gradients.append(grad)
            target = dest if take else None
            counts["changes"] += int(target is not default)
            return target
    return RetreatPilot


def run(path, resume=None):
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
    train, test = keys[:16], keys[88:96]
    if len(test)!=8 or set(train)&set(test):
        raise ValueError("Independent deck panel unavailable")
    lines = evolution_line_map(catalog)
    base = MODE_AGENTS["planning"]
    metadata = dict(version=1,features=FEATURES,catalog=hashlib.sha256(raw).hexdigest(),train=train)
    weights, epoch = [0.0]*len(FEATURES), 0
    if resume:
        saved = json.loads(Path(resume).read_text())
        if any(saved[k]!=v for k,v in metadata.items()):
            raise ValueError("Incompatible checkpoint")
        weights, epoch = saved["weights"], saved["epoch"]
        if len(weights)!=len(FEATURES) or not all(math.isfinite(w) and abs(w)<=1 for w in weights) or not 0<=epoch<=90:
            raise ValueError("Invalid checkpoint")

    if not resume or epoch != 2:
        raise ValueError("Expected completed stage 170 checkpoint")
    previous = json.loads(Path(resume).with_name("evaluation170.json").read_text())
    if previous["test"] != keys[80:88] or set(test)&set(previous["test"]):
        raise ValueError("Previous panel mismatch")
    energy = tuple(weights)
    frozen = learner(base,energy,None,dict(changes=0))
    weights = [0.0]*len(MOVE)
    print("RESUME175",epoch,"energy coefficients",len(energy),flush=True)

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

    for cycle in range(2):
        stats = dict(changes=0,eligible=0)
        records = []
        for i,x in enumerate(train):
            seed = 171000000+cycle*10000+i*100
            a = mobility(frozen,weights,Random(seed),stats)
            b = mobility(frozen,weights,Random(seed+50),stats)
            records.extend(play(x,train[(i+3+cycle)%16],seed,20,a,b).values())
        n = sum(len(v) for _,v in records)
        if not n:
            raise ValueError("No retreat learning observations")
        weights = update(weights,records)
        print("TRAIN175",cycle+1,len(records),n,stats,flush=True)
        Path("mobility175.json").write_text(json.dumps(dict(energy=saved,move_features=MOVE,
            move_weights=weights,move_epoch=cycle+1,source_run=52357446862)))

    stats = dict(changes=0,eligible=0)
    trial = mobility(frozen,tuple(weights),None,stats)
    rows = []
    for i,x in enumerate(test):
        y = test[(i+1)%8]
        for side,(a,b) in enumerate(((x,y),(y,x))):
            seed = 175000000+i*200+side*100
            runs = [play(a,b,seed,20,agent,base) for agent in (base,frozen,trial)]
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
        versus_energy=comparisons[1],outcomes=[{k:sum(row[i]==k for row in rows)
        for k in ("left","right","draw")} for i in (1,2,3)],**stats,promoted=False)
    print("RESULT175",json.dumps(summary),flush=True)
    Path("evaluation175.json").write_text(json.dumps(dict(summary=summary,test=test,rows=rows)))


if __name__ == "__main__":
    run(*sys.argv[1:])
