"""Self-play pilot: train a shared energy policy, never register it for production."""
import hashlib
import json
import math
from pathlib import Path
from random import Random
import sys

FEATURES = ["active", "bench", "attack", "damage", "ko", "survival", "risk", "cost", "setup"]


def features(o):
    return [int(o["attach"] == 0), int(o["attach"] not in (None, 0)),
            int(o["attack"] is not None), min(1, o["current_damage"]/150),
            int(o["immediate_ko"]), int(o["survives_worst_visible_reply"]),
            min(1, max(0,o["incoming_risk"]/150)), min(1,o["retreat_cost"]/3),
            min(1,o["setup_bonus"]/25)]


def choose(options, weights, rng):
    # One representative per destination. Keep decisive finishes and distant scores fixed.
    by_slot = {}
    for o in options:
        if options[0]["score"] - o["score"] <= 12 and o["immediate_ko"] == options[0]["immediate_ko"]:
            by_slot.setdefault(o["attach"], o)
    pool = list(by_slot.values())
    if len(pool) < 2:
        return options[0], None
    vectors = [features(o) for o in pool]
    logits = [(o["score"]-pool[0]["score"])/8 + sum(a*b for a,b in zip(weights,v))
              for o,v in zip(pool,vectors)]
    if rng is None:
        return pool[max(range(len(pool)), key=logits.__getitem__)], None
    probs = [math.exp(z-max(logits)) for z in logits]
    selected = rng.choices(range(len(pool)), weights=probs)[0]
    gradient = [x-sum(p*v[j] for p,v in zip(probs,vectors))/sum(probs)
                for j,x in enumerate(vectors[selected])]
    return pool[selected], gradient


def learner(base, weights, rng, stats):
    class EnergyPilot(base):
        def __init__(self, lines):
            super().__init__(lines)
            self.gradients = []

        def _sequence_options(self,p,foe,allow_energy=True,allow_retreat=True):
            options = super()._sequence_options(p,foe,allow_energy,allow_retreat)
            if not allow_energy or not options or p.energy_used:
                return options
            picked, grad = choose(options,weights,rng)
            if grad is not None:
                self.gradients.append(grad)
            if picked is options[0]:
                return options
            stats["changes"] += 1
            return [picked]+[o for o in options if o is not picked]

        def final_training_record(self,battle,seat):
            return self.gradients
    return EnergyPilot


def update(weights, records):
    delta = [0.0]*len(weights)
    for outcome, gradients in records:
        reward = {"left":1, "right":-1, "draw":0}[outcome]
        for v in gradients:
            for j, x in enumerate(v):
                delta[j] += reward*x
    return [max(-1.,min(1.,w+2*d/len(records))) for w,d in zip(weights,delta)]


def validate(result, records, seed, games):
    if (result["failed"] or result["completed"] != games or len(records) != games
            or set(records) != set(range(seed,seed+games))
            or any(o not in ("left","right","draw") for o,_ in records.values())):
        raise ValueError("Invalid or incomplete batch; no approval")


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
    train, test = keys[:16], keys[80:88]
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

    for _ in range(2):
        stats = dict(changes=0)
        records = []
        for i,x in enumerate(train):
            seed = 166000000+epoch*10000+i*100
            a = learner(base,weights,Random(seed),stats)
            b = learner(base,weights,Random(seed+50),stats)
            records.extend(play(x,train[(i+1+epoch%15)%16],seed,12,a,b).values())
        n = sum(len(v) for _,v in records)
        if not n:
            raise ValueError("No learning observations")
        weights = update(weights,records)
        epoch += 1
        print("TRAIN170",epoch,len(records),n,stats,flush=True)
        Path("energy170.json").write_text(json.dumps(dict(**metadata,epoch=epoch,weights=weights)))

    stats = dict(changes=0)
    trial = learner(base,tuple(weights),None,stats)
    rows = []
    for i,x in enumerate(test):
        y = test[(i+1)%8]
        for side,(a,b) in enumerate(((x,y),(y,x))):
            seed = 170000000+epoch*10000+i*200+side*100
            ref = play(a,b,seed,20,base,base)
            exp = play(a,b,seed,20,trial,base)
            rows.extend([s,ref[s][0],exp[s][0]] for s in sorted(ref))
    gains = sum(a!="left" and b=="left" for _,a,b in rows)
    losses = sum(a=="left" and b!="left" for _,a,b in rows)
    summary = dict(pairs=len(rows),invalid=0,gains=gains,losses=losses,
        outcomes=[{k:sum(row[i]==k for row in rows) for k in ("left","right","draw")} for i in (1,2)],
        **stats,**paired_metrics(gains,losses,len(rows)),promoted=False)
    if not gains+losses:
        summary["ci95_pp"] = None
    print("RESULT170",json.dumps(summary),flush=True)
    Path("evaluation170.json").write_text(json.dumps(dict(summary=summary,test=test,rows=rows)))


if __name__ == "__main__":
    run(*sys.argv[1:])
