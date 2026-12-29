"""Experimental reply and follow-up valuation, no production registration."""
from collections import Counter
from dataclasses import replace
from itertools import combinations
import hashlib
import json
from pathlib import Path
import sys
import numpy as np


from tools.look235 import forecast, trace, record


def basic_only(cards):
    stages=[c.stage for c in cards if c.kind=="pokemon"]
    return bool(stages) and not any(stages)


def route(parent,enable):
    class Diagnostic(parent):
        picks=0

        def configure_own_deck(self,cards):
            super().configure_own_deck(cards)
            # Empty evolution roster only for verified all-basic lists.
            if enable and basic_only(self._own_deck_roster):
                self._own_deck_roster=()
            return self

        def pick(self,*args,**kwargs):
            self.picks+=1
            return super().pick(*args,**kwargs)

        def final_training_record(self,b,seat):
            return [self.picks,self._execution_route]
    return Diagnostic


def run(path,task):
    from tools.parallel180 import policy, partner
    from tools.neural190 import pilot
    import batch_runner
    from tools.energy170 import FEATURES, validate
    from tools.mobility175 import MOVE
    from tools.prospective68 import eligible_decks, audit_registered_decks
    from gameplay_catalog import compile_deck, evolution_line_map
    from batch_runner import MODE_AGENTS, run_technical_batch
    raw = Path(path).read_bytes()
    catalog = json.loads(raw)
    decks, pool, names = eligible_decks(), {}, {}
    for name, info in audit_registered_decks(catalog,12,diverse=True)["decks"].items():
        if info["eligible"]:
            names.setdefault(info["signature"],name)
            pool.setdefault(info["signature"],decks[name])
    keys = sorted(pool,key=lambda s:hashlib.sha256(s.encode()).digest())
    prior=Path("prior/candidate195.json").read_bytes()
    if hashlib.sha256(prior).hexdigest()!="096a16eec4e606988e59682a71d703f0dc5b5f2294a1f351d0b3a5c5c31cf74c":
        raise ValueError("Unexpected parent")
    saved=json.loads(prior)
    if saved["catalog"]!=hashlib.sha256(raw).hexdigest():
        raise ValueError("Catalog mismatch")
    initial=saved["initial"]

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
    model=tuple(np.asarray(a) for a in saved["network"])
    neural=pilot(parent,Counter(),model=model)
    policies=[route(neural,False),route(neural,True),route(forecast(neural),True),
              route(forecast(neural,True),True)]
    focus=decks["c2_mega_mewtwo_x_ex_c1"]["signature"]
    basic=[x for x in keys if basic_only(compile_deck(pool[x]["cards"],catalog)[0]) and x!=focus]
    if task in ("focus","repeat"):
        jobs=[(focus,focus,270000000 if task=="focus" else 280000000,800)]
    else:
        shard=int(task)
        jobs=[(x,x,281000000+i*1000,48) for i,x in enumerate(basic) if i%6==shard]
    rows=[]
    for x,y,seed,n in jobs:
        opponent=base if x!=y else MODE_AGENTS["strategic"]
        runs=[play(x,y,seed,n,a,opponent) for a in policies]
        for key in sorted(runs[0]):
            rows.append([names[x],names[y],key,[r[key][0] for r in runs],
                         [r[key][1] for r in runs]])
    summary=dict(n=len(rows),wins=[sum(r[3][i]=="left" for r in rows) for i in range(4)],
                 draws=[sum(r[3][i]=="draw" for r in rows) for i in range(4)])
    for i in (1,2,3):
        margins=Counter()
        for x,y,_,results,_ in rows:
            margins[tuple(sorted((x,y)))]+=int(results[i]=="left")-int(results[0]=="left")
        summary[str(i)]=dict(gained=sum(r[3][i]=="left" and r[3][0]!="left" for r in rows),
            lost=sum(r[3][i]!="left" and r[3][0]=="left" for r in rows),
            worse=sum(x<0 for x in margins.values()),worst=min(margins.values()))
    summary["picks"]=[sum(r[4][i][0] for r in rows) for i in range(4)]
    summary["decks"]=len(jobs)
    summary["fallback"]=[sum(r[4][i][1]=="planning_v099_guardrail_all_basic" for r in rows) for i in range(4)]
    if summary["picks"][0] or not summary["picks"][1]:
        raise ValueError("Unexpected routing")
    print("RESULT235R",task,json.dumps(summary))
    Path(task+"235r.json").write_text(json.dumps(dict(summary=summary,rows=rows)))


if __name__=="__main__":
    run(*sys.argv[1:])
