"""Stage 181-185. Shadow diagnostics, seven local learners, equal-weight merge."""
from collections import Counter
from pathlib import Path
from itertools import combinations
import hashlib
import math
import json
import sys
from tools.energy170 import FEATURES, validate, choose, features
from tools.mobility175 import MOVE, decide
from tools.parallel180 import policy, partner, PROFILES, DIMS


def batches(worker, cycle):
    if worker not in range(7) or cycle not in range(10):
        raise ValueError("Invalid partition")
    for i in range(16):
        yield (i, (i+1+(worker+cycle)%15)%16,
               181000000+worker*100000+cycle*2000+i*100, 64 if i<10 else 60)


def valid(weights):
    return tuple(map(len,weights))==DIMS and all(math.isfinite(w) and abs(w)<=1 for v in weights for w in v)


def aggregate(parts, signature):
    if sorted(p["worker"] for p in parts)!=list(range(7)):
        raise ValueError("Incomplete or duplicate workers")
    for p in parts:
        if (p["signature"]!=signature or p["games"]!=10000 or p["invalid"] or
                len(p["rounds"])!=10 or sum(p["outcomes"].values())!=10000 or not valid(p["weights"])):
            raise ValueError("Rejected worker")
    return [[math.fsum(p["weights"][k][j] for p in parts)/7 for j in range(n)]
            for k,n in enumerate(DIMS)]


def monitor(base, before, after, stats):
    # Evaluate both deterministic policies on identical options without consuming RNG.
    class Shadow(base):
        def _sequence_options(self,p,foe,allow_energy=True,allow_retreat=True):
            opts = super()._sequence_options(p,foe,allow_energy,allow_retreat)
            if allow_energy and opts and not p.energy_used:
                stats["energy_calls"] += 1
                slots = {}
                for o in opts:
                    if opts[0]["score"]-o["score"]<=12 and opts[0]["immediate_ko"]==o["immediate_ko"]:
                        slots.setdefault(o["attach"],o)
                if len(slots)>1:
                    stats["energy_choices"] += 1
                    if len({tuple(features(o)) for o in slots.values()})==1:
                        stats["identical_features"] += 1
                    a,b = [choose(opts,w[0],None)[0]["attach"] for w in (before,after)]
                    stats["energy_vs_parent"] += int(a!=b)
                    stats["energy_vs_planning"] += int(b!=opts[0]["attach"])
            return opts

        def _retreat_option(self,battle):
            result = super()._retreat_option(battle)
            opts = getattr(self,"move_options",[])
            stay = next((o for o in opts if o["retreat"] is None),None)
            move = next((o for o in opts if o["retreat"] is not None),None)
            stats["retreat_calls"] += 1
            if stay and move:
                a,b = [decide(stay,move,self.RETREAT_MIN_GAIN,w[1],None)[0] for w in (before,after)]
                if b is not None:
                    stats["retreat_choices"] += 1
                    stats["retreat_vs_parent"] += int(a!=b)
            return result
    return Shadow


def run(path, task):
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
    prior = Path("prior/candidate180.json").read_bytes()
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

    if task=="diagnose":
        stats = Counter()
        shadow = monitor(base,saved["initial"],initial,stats)
        probe = policy(shadow,initial,None,Counter(),Counter())
        for i,x in enumerate(train):
            play(x,train[(i+1)%16],182000000+i*100,12,probe,base)
        stats["max_weight_shift"] = [max(abs(x-y) for x,y in zip(a,b))
                                     for a,b in zip(saved["initial"],initial)]
        print("PROBE181",json.dumps(stats))
        Path("prior/diagnosis.json").write_text(json.dumps(stats))
        return
    if task!="evaluate":
        worker = int(task)
        counts, outcomes = Counter(), Counter()
        local, rounds = initial, []
        for cycle in range(10):
            grad = [[0.0]*n for n in DIMS]
            for i,j,start,games in batches(worker,cycle):
                left = policy(base,local,start+1000000,Counter(),Counter())
                right = policy(base,partner(local,worker),start+2000000,Counter(),Counter())
                data = play(train[i],train[j],start,games,left,right)
                for outcome,vectors in data.values():
                    outcomes[outcome] += 1
                    reward = {"left":1,"right":-1,"draw":0}[outcome]
                    for v in vectors:
                        k = DIMS.index(len(v))
                        counts[("energy","retreat")[k]] += 1
                        for idx,x in enumerate(v):
                            grad[k][idx] += reward*x
            local = [[max(-1.,min(1.,w+2*d/1000)) for w,d in zip(start,delta)]
                     for start,delta in zip(local,grad)]
            rounds.append(local)
        part = dict(worker=worker,profile=list(PROFILES)[worker],signature=signature,
                    weights=local,rounds=rounds,games=sum(outcomes.values()),
                    outcomes=outcomes,invalid=0,counts=counts)
        Path(f"part-{worker}.json").write_text(json.dumps(part))
        return

    parts = [json.loads(f.read_text()) for f in sorted(Path("parts").glob("part-*.json"))]
    weights = aggregate(parts,signature)
    test = keys[104:112]
    if len(test)!=8 or set(test)&set(train) or json.loads(Path("prior/evaluation180.json").read_text())["test"]!=keys[96:104]:
        raise ValueError("Independent deck panel unavailable")
    counts = {name:sum(p["counts"].get(name,0) for p in parts) for name in ("energy","retreat")}
    if min(counts.values())<=0:
        raise ValueError("No training signal")
    print("MERGE185",len(parts),sum(p["games"] for p in parts),counts,flush=True)
    previous = policy(base,initial,None,Counter(),Counter())
    energy, retreat = Counter(), Counter()
    stats = Counter()
    trial = policy(monitor(base,initial,weights,stats),weights,None,energy,retreat)
    rows = []
    for i,(x,y) in enumerate(combinations(test,2)):
        for side,(a,b) in enumerate(((x,y),(y,x))):
            seed = 185000000+i*100+side*40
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
        for k in ("left","right","draw")} for i in (1,2,3)],energy_changes=energy["changes"],retreat_changes=retreat["changes"],promoted=False)
    print("SHADOW185",json.dumps(stats))
    print("RESULT185",json.dumps(summary),flush=True)
    Path("candidate185.json").write_text(json.dumps(dict(weights=weights,initial=initial,
        features=[FEATURES,MOVE],train=train,signature=signature,counts=counts,source=52360575943,
        catalog=saved["catalog"],promoted=False)))
    Path("evaluation185.json").write_text(json.dumps(dict(summary=summary,test=test,rows=rows,shadow=stats)))


if __name__ == "__main__":
    run(*sys.argv[1:])
