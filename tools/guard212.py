"""Diagnostic replays only. No policy fitting or promotion."""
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

from tools.diagnostic205 import check_replay
from copy import copy


from tools.guard210 import purpose


from tools.guard211 import instrument, measure


def preserve(slot, before, after):
    return slot == 0 and before == "enable" and after != "enable"


def combined(neural):
    class Active(instrument(neural,True)):
        def pick(self,p,foe,opts,default,kind):
            chosen=super().pick(p,foe,opts,default,kind)
            if kind=="attach" and chosen is not default and len(p.energy_types)==1 and default["attach"]==0:
                before,after=[purpose(self._context_battle,p,foe,o["attach"]) for o in (default,chosen)]
                if preserve(default["attach"],before,after):
                    self.moves["active_veto"]+=1
                    return default
            return chosen
    return Active


def delta(rows,key,base):
    return sum(int(r[key][0]=="left")-int(r[base][0]=="left") for r in rows)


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
    checkpoint = Path("prior/candidate195.json").read_bytes()
    report = json.loads(Path("prior/fresh195.json").read_text())
    candidate = json.loads(checkpoint)
    panel = keys[128:136]
    if (hashlib.sha256(checkpoint).hexdigest()!=report["checkpoint"] or panel!=report["test"]
            or candidate["initial"]!=initial or candidate["catalog"]!=saved["catalog"]):
        raise ValueError("Wrong panel or checkpoint")
    expected = {row[0]:row for row in report["rows"]}
    if len(expected)!=5600:
        raise ValueError("Incomplete reference")
    names = [labels[x] for x in panel]

    model = tuple(np.asarray(x) for x in candidate["network"])
    neural = pilot(parent,Counter(),model=model)
    agents=dict(reference=instrument(base), neural=instrument(neural), guarded=instrument(neural,True))
    agents["active"]=combined(neural)
    start={"replay":192,"fresh":200,"replica":208}[task]
    panel=keys[start:start+8]
    print("Deck count",len(keys))
    if len(panel)!=8 or set(panel)&set(candidate["train"]+report["test"]+train):
        raise ValueError("Independent panel unavailable")
    rows=[]
    for i,(x,y) in enumerate(combinations(range(8),2)):
        for side,(a,b) in enumerate(((x,y),(y,x))):
            seed=(211000000+(start-192)*100000)+i*1000+side*200
            games=40
            runs={k:play(panel[a],panel[b],seed,games,agent,instrument(base))
                  for k,agent in agents.items()}
            for s in range(seed,seed+games):
                rows.append(dict(seed=s,own=a,opp=b,**{k:data[s] for k,data in runs.items()}))
    summary={k:measure([r[k] for r in rows]) for k in agents}
    summary["vetoes"]=sum(r["active"][1]["moves"].get("active_veto",0) for r in rows)
    for base in ("guarded","reference"):
        changes=Counter(delta([r],"active",base) for r in rows)
        pairs=[delta([r for r in rows if {r["own"],r["opp"]}==set(pair)],"active",base)
               for pair in combinations(range(8),2)]
        summary[base+"_comparison"]=dict(gains=changes[1],losses=changes[-1],
            worst=min(pairs),better=sum(x>0 for x in pairs),worse=sum(x<0 for x in pairs))
    print("RESULT212",task,json.dumps(summary))
    Path(task+"212.json").write_text(json.dumps(dict(panel=panel,summary=summary,rows=rows)))


if __name__=="__main__":
    run(*sys.argv[1:])
