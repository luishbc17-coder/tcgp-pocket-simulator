"""Collect comparative examples then independently evaluate one frozen learner."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
from tools.dispatch240 import PARENT
from tools.neural190 import pilot
from tools.scale260 import network
from tools.teach300 import collect,policy as learned_policy
from tools.analysis300 import train_jobs,val_jobs,roster,OPPONENTS,REFERENCE

def run(path,phase,task):
    from tools.parallel180 import policy
    from tools.parallel185 import valid
    from tools.energy170 import validate
    from tools.prospective68 import eligible_decks, audit_registered_decks
    from gameplay_catalog import compile_deck,evolution_line_map
    from batch_runner import MODE_AGENTS,run_technical_batch
    from battle_audit import AuditedBattle
    from pilot_ablation import _state
    raw=Path(path).read_bytes()
    catalog=json.loads(raw)
    decks,pool=eligible_decks(),{}
    for name,info in audit_registered_decks(catalog,12,diverse=True)["decks"].items():
        if info["eligible"]:pool.setdefault(info["signature"],decks[name])
    keys=sorted(pool,key=lambda s:hashlib.sha256(s.encode()).digest())
    prior=Path("prior/candidate215.json").read_bytes()
    saved=json.loads(prior)
    initial=saved["initial"]
    if (len(keys)<328 or hashlib.sha256(prior).hexdigest()!=PARENT or PARENT!=REFERENCE
        or saved["games"]!=2000000 or saved["train"]!=keys[:16]+keys[144:192]+keys[248:280]
        or not valid(initial) or saved["catalog"]!=hashlib.sha256(raw).hexdigest()):
        raise ValueError("Incompatible frozen checkpoint")
    learn=saved["train"]
    panels=roster(keys,learn)
    lines=evolution_line_map(catalog)
    parent=policy(MODE_AGENTS["planning"],initial,None,Counter(),Counter())
    previous=pilot(parent,Counter(),model=network(saved))
    compiled={}
    def get(key):
        if key not in compiled:
            spec=pool[key]
            cards,errors=compile_deck(spec["cards"],catalog)
            if errors:raise ValueError("Invalid roster deck")
            compiled[key]=(cards,tuple(spec["energy_types"]))
        return compiled[key]
    rows=[]
    if phase=="collect":
        for opp,i,j,seeds in train_jobs(int(task)):
            a,ea=get(learn[i]);b,eb=get(learn[j])
            for offset,seed in enumerate(seeds):
                rows.append(collect(previous,MODE_AGENTS[OPPONENTS[opp]],(a,b),(ea,eb),lines,seed,offset,AuditedBattle,_state))
        out=dict(rows=rows,reference=REFERENCE,train=learn)
        prefix="teach"
    elif phase=="evaluate":
        model_bytes=Path("candidate300.json").read_bytes()
        model=json.loads(model_bytes)
        if model["reference"]!=REFERENCE or model["train"]!=learn or model["holdout_fit"] or model["promoted"]:
            raise ValueError("Candidate metadata inconsistency")
        candidate=learned_policy(previous,model)
        def play(x,y,batch,agent,rival):
            a,ea=get(x);b,eb=get(y)
            data={}
            result=run_technical_batch(a,b,energy_left=ea,energy_right=eb,
                left_payload=pool[x],right_payload=pool[y],games=len(batch),seed=batch.start,
                line_map=lines,keep_replay=False,collect_details=False,agent_modes=("planning","planning"),
                agent_factories=(agent,rival),policy_ids=(agent.__name__,rival.__name__),
                experience_sink=lambda s,i,o,r:data.update({s:(o,r)}))
            validate(result,data,batch.start,len(batch))
            return data
        for panel,opp,i,j,batch in val_jobs(int(task)):
            r=panels[panel];rival=MODE_AGENTS[OPPONENTS[opp]]
            old=play(r[i],r[j],batch,previous,rival)
            new=play(r[i],r[j],batch,candidate,rival)
            for seed in batch:
                counts=new[seed][1]
                if not isinstance(counts,dict) or set(counts)-{"attach","retreat"} or sum(counts.values()) not in (0,1):
                    raise ValueError("Invalid intervention telemetry")
                rows.append([seed,old[seed][0],new[seed][0],sum(counts.values()),next(iter(counts),None)])
        out=dict(rows=rows,reference=REFERENCE,rosters=panels,model=hashlib.sha256(model_bytes).hexdigest())
        prefix="teachval"
    else:raise ValueError("Unknown experiment phase")
    Path(f"{prefix}-{task}.json").write_text(json.dumps(out,allow_nan=False))

if __name__=="__main__":run(*sys.argv[1:])
