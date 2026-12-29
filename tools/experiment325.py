"""Sample reachable supporter states then compare independently perturbed continuations."""
from collections import Counter
from random import Random
import hashlib
import json
from pathlib import Path
import sys
from tools.dispatch240 import PARENT
from tools.neural190 import pilot
from tools.scale260 import network
from tools.analysis325 import jobs,REFERENCE,MEMORY_SHA,FROZEN_HASH,MAX_STATES,assert_frozen
from tools.resource325 import play,evaluate

def run(path,task):
    from tools.parallel180 import policy
    from tools.parallel185 import valid
    from tools.prospective68 import eligible_decks,audit_registered_decks
    from gameplay_catalog import compile_deck,evolution_line_map
    from batch_runner import MODE_AGENTS
    from battle_audit import AuditedBattle
    from pilot_ablation import _state
    assert_frozen()
    raw=Path(path).read_bytes();catalog=json.loads(raw)
    decks,pool=eligible_decks(),{}
    for name,info in audit_registered_decks(catalog,12,diverse=True)["decks"].items():
        if info["eligible"]:pool.setdefault(info["signature"],decks[name])
    keys=sorted(pool,key=lambda s:hashlib.sha256(s.encode()).digest())
    prior=Path("memory/models/candidate215.json").read_bytes()
    saved=json.loads(prior);initial=saved["initial"]
    if (len(keys)<328 or hashlib.sha256(prior).hexdigest()!=REFERENCE or PARENT!=REFERENCE
        or saved["games"]!=2000000 or saved["train"]!=keys[:16]+keys[144:192]+keys[248:280]
        or not valid(initial) or saved["catalog"]!=hashlib.sha256(raw).hexdigest()):
        raise ValueError("Archived reference incompatible")
    learn=saved["train"];lines=evolution_line_map(catalog)
    parent=policy(MODE_AGENTS["planning"],initial,None,Counter(),Counter())
    previous=pilot(parent,Counter(),model=network(saved))
    compiled={}
    def get(key):
        if key not in compiled:
            spec=pool[key];cards,errors=compile_deck(spec["cards"],catalog)
            if errors:raise ValueError("Invalid roster")
            compiled[key]=(cards,tuple(spec["energy_types"]))
        return compiled[key]
    worker=int(task);rng=Random(325000+worker);sample=[];scout=eligible=0
    for opp,i,j,seeds in jobs(worker):
        a,ea=get(learn[i]);b,eb=get(learn[j]);rival=MODE_AGENTS[("strategic","planning")[opp]]
        for offset,seed in enumerate(seeds):
            record,_,_=play(previous,rival,(a,b),(ea,eb),lines,seed,offset,AuditedBattle,_state)
            scout+=1
            if record is not None:
                eligible+=1
                payload=(rival,(a,b),(ea,eb),seed,offset,record)
                if len(sample)<MAX_STATES:sample.append(payload)
                else:
                    k=rng.randrange(eligible)
                    if k<MAX_STATES:sample[k]=payload
    rows=[]
    for rival,decks,zones,seed,offset,rec in sorted(sample,key=lambda t:t[3]):
        rows.append(evaluate(previous,rival,decks,zones,lines,seed,offset,AuditedBattle,_state,rec))
    Path(f"resource-{task}.json").write_text(json.dumps(dict(reference=REFERENCE,memory_sha=MEMORY_SHA,rule_sha=FROZEN_HASH,train=learn,
        scout=scout,eligible=eligible,rows=rows),allow_nan=False))

if __name__=="__main__":run(*sys.argv[1:])
