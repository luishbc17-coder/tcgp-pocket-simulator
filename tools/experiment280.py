"""Training roster only: verify executed standard-action alternatives."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
from tools.dispatch240 import PARENT
from tools.neural190 import pilot
from tools.scale260 import network
from tools.boundary280 import replay_pair
from tools.analysis280 import jobs

def run(path,task):
    from tools.parallel180 import policy
    from tools.parallel185 import valid
    from tools.energy170 import FEATURES, validate
    from tools.mobility175 import MOVE
    from tools.prospective68 import eligible_decks, audit_registered_decks
    from gameplay_catalog import compile_deck, evolution_line_map
    from batch_runner import MODE_AGENTS
    from battle_audit import AuditedBattle
    from pilot_ablation import _state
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

    parent = policy(base,initial,None,Counter(),Counter())
    learn=saved["train"]
    test=keys[296:326]
    if len(set(learn))!=96 or set(learn)&set(test):
        raise ValueError("Panel overlap")
    previous=pilot(parent,Counter(),model=network(saved))
    strategic=MODE_AGENTS["strategic"]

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

    compiled={}
    def get(key):
        if key not in compiled:
            spec=pool[key]
            cards,errors=compile_deck(spec["cards"],catalog)
            if errors:
                raise ValueError("Invalid training deck")
            compiled[key]=(cards,tuple(spec["energy_types"]))
        return compiled[key]

    rows=[]
    for i,j,seeds in jobs(int(task)):
        a,ea=get(learn[i])
        b,eb=get(learn[j])
        for offset,seed in enumerate(seeds):
            rows.append(replay_pair(previous,new,strategic,(a,b),(ea,eb),lines,seed,offset,AuditedBattle,_state))
    Path(f"boundary-{task}.json").write_text(json.dumps(dict(rows=rows,
        signature=hashlib.sha256(Path("candidate260-225.json").read_bytes()).hexdigest())))

if __name__=="__main__":
    run(*sys.argv[1:])
