"""Frozen 215 vs 260 by decision type. All four policies share the same planner."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
from tools.dispatch240 import PARENT
from tools.neural190 import pilot
from tools.scale260 import network
from tools.schedule260 import eval_schedule
from tools.analysis270 import seeds, MODES


def hybrid(parent,old,new,mode):
    class Hybrid(old):
        def pick(self,p,foe,opts,default,kind):
            if kind not in ("attach","retreat"):
                raise ValueError(kind)
            if mode==kind or mode=="both":
                return new.pick(self,p,foe,opts,default,kind)
            action=old.pick(self,p,foe,opts,default,kind)
            if mode=="prior" and not self.samples:
                other=new.pick(self,p,foe,opts,default,kind)
                if action[kind]!=other[kind]:
                    self.samples.append(kind)
            return action
    Hybrid.__name__=mode
    return Hybrid


def run(path,task):
    from tools.parallel180 import policy
    from tools.parallel185 import valid
    from tools.energy170 import FEATURES, validate
    from tools.mobility175 import MOVE
    from tools.prospective68 import eligible_decks, audit_registered_decks
    from gameplay_catalog import compile_deck, evolution_line_map
    from batch_runner import MODE_AGENTS, run_technical_batch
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
    agents=[hybrid(parent,previous,new,m) for m in MODES]
    rows=[]
    worker=int(task)
    for group,i,j,_ in eval_schedule(worker):
        batch=seeds(group)
        runs=[play(test[i],test[j],batch.start,len(batch),a,strategic) for a in agents]
        for seed in batch:
            results=[r[seed][0] for r in runs]
            events=runs[0][seed][1]
            if not events and len(set(results))>1:
                raise ValueError("Outcome changed without divergence")
            rows.append([seed,results,events[0] if events else "same"])
    Path(f"paired-{worker}.json").write_text(json.dumps(dict(rows=rows,
        signature=hashlib.sha256(Path("candidate260-225.json").read_bytes()).hexdigest())))


if __name__=="__main__":
    run(*sys.argv[1:])
