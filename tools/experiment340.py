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
from tools.analysis340 import jobs,roster,MEMORY_SHA,FROZEN_HASH,MAIN_SHA,NEURAL195_SHA,FIRST_CAP,LATER_CAP,assert_frozen
from tools.analysis315 import REFERENCE
from tools.transfer340 import paired
from tools.repeat320 import audit_later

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
    compiled={}
    def get(key):
        if key not in compiled:
            spec=pool[key];cards,errors=compile_deck(spec["cards"],catalog)
            if errors:raise ValueError("Invalid roster")
            compiled[key]=(cards,tuple(spec["energy_types"]))
        return compiled[key]
    from neural195 import Neural195Direct,parameters
    raw195=Path("candidate195.json").read_bytes()
    if hashlib.sha256(raw195).hexdigest()!=NEURAL195_SHA:raise ValueError("Main checkpoint mismatch")
    saved195=json.loads(raw195);neural_train=saved195["train"]
    if (len(set(neural_train))!=64 or saved195["catalog"]!=hashlib.sha256(raw).hexdigest()
        or not set(neural_train)<=set(learn) or saved195["games"]!=700000):raise ValueError("Main checkpoint provenance")
    parameters()
    panels=roster(keys,learn,neural_train)
    worker=int(task);rows=[];rng=Random(340000+worker);reservoir={"first":[],"later":[]};seen={"first":0,"later":0}
    for panel,opp,i,j,seeds in jobs(worker):
        a,ea=get(panels[panel][i]);b,eb=get(panels[panel][j]);rival=MODE_AGENTS[("strategic","planning")[opp]]
        for offset,seed in enumerate(seeds):
            row,rr=paired(Neural195Direct,rival,(a,b),(ea,eb),lines,seed,offset,AuditedBattle,_state)
            rows.append(row)
            choices=[("first",FIRST_CAP,rr[0])] if rr else []
            if len(rr)>1:choices.append(("later",LATER_CAP,rng.choice(rr[1:])))
            for kind,cap,rec in choices:
                seen[kind]+=1
                payload=(rival,(a,b),(ea,eb),seed,offset,rec)
                if len(reservoir[kind])<cap:reservoir[kind].append(payload)
                else:
                    k=rng.randrange(seen[kind])
                    if k<cap:reservoir[kind][k]=payload
    audit={kind:[audit_later(Neural195Direct,rival,decks,zones,lines,seed,offset,AuditedBattle,_state,rec)
                 for rival,decks,zones,seed,offset,rec in sorted(sample,key=lambda t:t[3])]
           for kind,sample in reservoir.items()}
    Path(f"transfer-{task}.json").write_text(json.dumps(dict(reference=NEURAL195_SHA,memory_sha=MEMORY_SHA,
        rule_sha=FROZEN_HASH,main_sha=MAIN_SHA,rosters=panels,train=learn,neural_train=neural_train,
        rows=rows,audit=audit),allow_nan=False))

if __name__=="__main__":run(*sys.argv[1:])
