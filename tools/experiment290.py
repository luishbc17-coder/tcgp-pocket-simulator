"""Validate one frozen candidate on reserved rosters and independent seeds."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
from tools.dispatch240 import PARENT
from tools.neural190 import pilot
from tools.scale260 import network
from tools.analysis290 import (jobs, roster, assert_frozen, CANDIDATE_SIGNATURE, GATE_SHA, OPPONENTS)
from tools.gate285 import policy as gate_policy

def run(path,task):
    from tools.parallel180 import policy
    from tools.parallel185 import valid
    from tools.energy170 import FEATURES, validate
    from tools.mobility175 import MOVE
    from tools.prospective68 import eligible_decks, audit_registered_decks
    from gameplay_catalog import compile_deck, evolution_line_map
    from batch_runner import MODE_AGENTS, run_technical_batch
    assert_frozen("tools/gate285.py")
    raw = Path(path).read_bytes()
    catalog = json.loads(raw)
    decks, pool = eligible_decks(), {}
    for name, info in audit_registered_decks(catalog,12,diverse=True)["decks"].items():
        if info["eligible"]:
            pool.setdefault(info["signature"],decks[name])
    keys = sorted(pool,key=lambda s:hashlib.sha256(s.encode()).digest())
    train = keys[:16]
    if len(keys)<328:
        raise ValueError("Missing evaluation decks")
    prior = Path("prior/candidate215.json").read_bytes()
    saved = json.loads(prior)
    initial = saved["initial"]
    if (hashlib.sha256(prior).hexdigest()!=PARENT or saved["games"]!=2000000
            or saved["train"]!=train+keys[144:192]+keys[248:280] or not valid(initial)
            or saved["catalog"]!=hashlib.sha256(raw).hexdigest()):
        raise ValueError("Incompatible checkpoint")
    signature = hashlib.sha256(prior+Path("tools/scale260.py").read_bytes()+Path('tools/schedule260.py').read_bytes()).hexdigest()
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
    learn=saved["train"]
    test=keys[296:326]
    if len(set(learn))!=96 or set(learn)&set(test):
        raise ValueError("Panel overlap")
    previous=pilot(parent,Counter(),model=network(saved))
    panels=roster(keys,learn)

    def checkpoint(stop):
        if not stop:
            return saved
        d=json.loads(Path(f"candidate260-{stop}.json").read_text())
        if d["signature"]!=signature or d["additional_games"]!=stop*20000 or d["train"]!=learn:
            raise ValueError("Checkpoint mismatch")
        return d

    candidate=checkpoint(225)
    if candidate["initial"]!=initial or candidate["catalog"]!=saved["catalog"]:
        raise ValueError("Changed baseline")
    new=pilot(parent,Counter(),model=network(candidate))
    digest=hashlib.sha256(Path("candidate260-225.json").read_bytes()).hexdigest()
    if digest!=CANDIDATE_SIGNATURE:
        raise ValueError("Frozen candidate checksum mismatch")
    agent=gate_policy(previous,new,"energy_gate")
    agents=[previous,agent]
    rows=[]
    worker=int(task)
    for panel,opponent,i,j,batch in jobs(worker):
        r=panels[panel]
        rival=MODE_AGENTS[OPPONENTS[opponent]]
        runs=[play(r[i],r[j],batch.start,len(batch),a,rival) for a in agents]
        for seed in batch:
            results=[r[seed][0] for r in runs]
            counts=runs[1][seed][1]
            if not isinstance(counts,dict) or set(counts)-{"attach"}:
                raise ValueError("Unexpected gate telemetry")
            rows.append([seed,*results,counts.get("attach",0)])
    Path(f"validate-{worker}.json").write_text(json.dumps(dict(rows=rows,
        signature=digest,gate_sha=GATE_SHA,rosters=panels)))


if __name__ == "__main__":
    run(*sys.argv[1:])

