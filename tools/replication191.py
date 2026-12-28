"""Independent frozen replication, no fitting or sampling."""
from tools.neural190 import pilot
from collections import Counter
from itertools import combinations
import hashlib
import numpy as np
import json
from pathlib import Path
import sys
from math import comb

def run(path):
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
    test = keys[120:128]
    if len(test)!=8 or json.loads(Path("prior/evaluation190.json").read_text())["test"]!=keys[112:120]:
        raise ValueError("Invalid panel")
    stats = Counter()
    previous = parent
    trial = pilot(parent,stats,model=model)
    rows = []
    for i,(x,y) in enumerate(combinations(test,2)):
        for side,(a,b) in enumerate(((x,y),(y,x))):
            seed = 191000000+i*1000+side*200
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
    print("RESULT191",json.dumps(summary))
    Path("replication191.json").write_text(json.dumps(dict(summary=summary,rows=rows,test=test,
        checkpoint=hashlib.sha256(prior).hexdigest())))


if __name__=="__main__":
    run(sys.argv[1])
