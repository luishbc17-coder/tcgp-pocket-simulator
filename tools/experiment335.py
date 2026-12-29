"""Sample reachable supporter states then compare independently perturbed continuations."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
from tools.dispatch240 import PARENT
from tools.neural190 import pilot
from tools.scale260 import network
from tools.analysis335 import jobs,roster,REFERENCE,MEMORY_SHA,FROZEN_HASH,MAIN_SHA,NEURAL195_SHA,assert_frozen
from tools.release335 import compare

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
    panels=roster(keys,learn)
    from neural195 import Neural195Direct,parameters
    if hashlib.sha256(Path("candidate195.json").read_bytes()).hexdigest()!=NEURAL195_SHA:
        raise ValueError("Production checkpoint mismatch")
    parameters()
    production={"strategic":MODE_AGENTS["strategic"],"planning_v0915":MODE_AGENTS["planning_v0915"],
                "neural_195_direct":Neural195Direct}
    worker=int(task);rows=[]
    for panel,opp,i,j,seeds in jobs(worker):
        a,ea=get(panels[panel][i]);b,eb=get(panels[panel][j]);rival=MODE_AGENTS[("strategic","planning")[opp]]
        for offset,seed in enumerate(seeds):
            rows.append(compare(production,previous,rival,(a,b),(ea,eb),lines,seed,offset,AuditedBattle,_state))
    Path(f"release-{task}.json").write_text(json.dumps(dict(reference=REFERENCE,memory_sha=MEMORY_SHA,
        rule_sha=FROZEN_HASH,main_sha=MAIN_SHA,neural195_sha=NEURAL195_SHA,rosters=panels,train=learn,
        rows=rows),allow_nan=False))

if __name__=="__main__":run(*sys.argv[1:])
