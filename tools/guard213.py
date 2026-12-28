"""Locked candidate 195 vs planning. No tuning or production changes."""
from collections import Counter
from itertools import combinations
from pathlib import Path
import hashlib
import json
import sys

GAMES = 252
STARTS = (200, 208, 216, 224)


def schedule(task):
    panel, shard = divmod(int(task), 4)
    if not 0 <= panel < len(STARTS):
        raise ValueError("Unknown shard")
    for i, (x, y) in enumerate(combinations(range(8), 2)):
        if i % 4 == shard:
            for side, (a, b) in enumerate(((x, y), (y, x))):
                yield a, b, 213000000 + panel*100000 + i*1000 + side*500


def run(path, task):
    import numpy as np
    from tools.neural190 import pilot
    from tools.guard211 import instrument
    from tools.parallel180 import policy
    from tools.parallel185 import valid
    from tools.energy170 import FEATURES, validate
    from tools.mobility175 import MOVE
    from tools.prospective68 import eligible_decks, audit_registered_decks
    from gameplay_catalog import compile_deck, evolution_line_map
    from batch_runner import MODE_AGENTS, run_technical_batch
    raw = Path(path).read_bytes()
    catalog = json.loads(raw)
    decks, pool, labels = eligible_decks(), {}, {}
    for name, info in audit_registered_decks(catalog,12,diverse=True)["decks"].items():
        if info["eligible"]:
            labels.setdefault(info["signature"],name)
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
    checkpoint = Path("prior/candidate195.json").read_bytes()
    report = json.loads(Path("prior/fresh195.json").read_text())
    candidate = json.loads(checkpoint)
    panel = keys[128:136]
    if (hashlib.sha256(checkpoint).hexdigest()!=report["checkpoint"] or panel!=report["test"]
            or candidate["initial"]!=initial or candidate["catalog"]!=saved["catalog"]):
        raise ValueError("Wrong panel or checkpoint")
    model = tuple(np.asarray(x) for x in candidate["network"])
    neural = pilot(parent,Counter(),model=model)
    start = STARTS[int(task)//4]
    panel = keys[start:start+8]
    if len(panel)!=8 or set(panel)&set(candidate["train"]+report["test"]+train):
        raise ValueError("Panel overlaps training or previous holdout")
    rows = []
    ref, net = instrument(base), instrument(neural)
    for a,b,seed in schedule(task):
        outcomes = []
        for agent in (ref, net):
            result = play(panel[a],panel[b],seed,GAMES,agent,ref)
            outcomes.append("".join(result[i][0][0] for i in range(seed,seed+GAMES)))
        rows.append([a,b,seed,*outcomes])
    Path(f"part{task}.json").write_text(json.dumps(dict(
        panel=panel,names=[labels[x] for x in panel],model=report["checkpoint"],rows=rows)))


def compare(rows):
    counts = Counter((x,y) for a,b,seed,left,right in rows for x,y in zip(left,right))
    n = sum(counts.values())
    w = sum(v for (x,y),v in counts.items() if x=="l")
    z = sum(v for (x,y),v in counts.items() if y=="l")
    return dict(n=n,ref=w,net=z,pp=round(100*(z-w)/n,3),
                gains=z-counts["l","l"],losses=w-counts["l","l"],
                draws=[sum(v for k,v in counts.items() if k[i]=="d") for i in (0,1)])


def aggregate():
    from random import Random
    rng = Random(213)
    seen = set()
    models = set()
    total = []
    details = []
    for index,start in enumerate(STARTS):
        rows = []
        for task in range(index*4,index*4+4):
            data = json.loads(Path(f"part{task}.json").read_text())
            models.add(data["model"])
            if task%4==0:
                panel,names = data["panel"],data["names"]
                if len(set(panel))!=8 or seen.intersection(panel):
                    raise ValueError("Repeated deck")
                seen.update(panel)
            if panel!=data["panel"] or names!=data["names"] or len(models)!=1:
                raise ValueError("Mismatched shard")
            if [tuple(r[:3]) for r in data["rows"]]!=list(schedule(task)):
                raise ValueError("Schedule mismatch")
            for a,b,seed,x,y in data["rows"]:
                if len(x)!=GAMES or len(y)!=GAMES or set(x+y)-set("lrd"):
                    raise ValueError("Incomplete outcomes")
                rows.append((a,b,seed,x,y))
        pairs = []
        for i,j in combinations(range(8),2):
            subset = [r for r in rows if set(r[:2])=={i,j}]
            pairs.append(dict(decks=[names[i],names[j]],**compare(subset),
                              directions=[compare([r]) for r in subset]))
        pairs.sort(key=lambda p:p["pp"])
        d = [p["net"]-p["ref"] for p in pairs]
        boot = sorted(sum(rng.choices(d,k=28))*100/(56*GAMES) for _ in range(10000))
        summary = dict(start=start,**compare(rows),ci=[round(boot[k],3) for k in (250,9749)],
                       worse=sum(v<0 for v in d),worst=pairs[0]["pp"])
        print("PANEL213",json.dumps(summary),json.dumps(pairs[0]["decks"]))
        details.append(dict(summary=summary,pairs=pairs))
        total.extend(rows)
    print("TOTAL213",json.dumps(compare(total)))
    Path("report213.json").write_text(json.dumps(dict(model=models.pop(),panels=details,total=compare(total))))


if __name__=="__main__":
    if sys.argv[1]=="aggregate":
        aggregate()
    else:
        run(*sys.argv[1:])
