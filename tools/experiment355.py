"""Paired equal-budget information-set tree pilot versus frozen teacher 350."""
import hashlib,json,sys
from pathlib import Path
from tools.analysis355 import jobs,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH,assert_frozen
from tools.analysis335 import roster
from tools.analysis315 import REFERENCE
from tools.teacher350 import play as flat_play,SCORE,DISCOVERY
from tools.ismcts355 import play as tree_play

def run(path,task):
    from tools.prospective68 import eligible_decks,audit_registered_decks
    from gameplay_catalog import compile_deck,evolution_line_map
    from batch_runner import MODE_AGENTS
    from battle_audit import AuditedBattle
    from pilot_ablation import _state
    from tools.parallel185 import valid
    from neural195 import Neural195Direct,parameters
    assert_frozen();raw=Path(path).read_bytes();catalog=json.loads(raw)
    decks,pool=eligible_decks(),{}
    for name,info in audit_registered_decks(catalog,12,diverse=True)["decks"].items():
        if info["eligible"]:pool.setdefault(info["signature"],decks[name])
    keys=sorted(pool,key=lambda s:hashlib.sha256(s.encode()).digest())
    prior=Path("memory/models/candidate215.json").read_bytes();saved=json.loads(prior)
    learn=saved["train"]
    if (len(keys)<328 or hashlib.sha256(prior).hexdigest()!=REFERENCE or
        saved["games"]!=2000000 or learn!=keys[:16]+keys[144:192]+keys[248:280] or
        not valid(saved["initial"]) or saved["catalog"]!=hashlib.sha256(raw).hexdigest()):
        raise ValueError("Reference provenance")
    raw195=Path("candidate195.json").read_bytes();saved195=json.loads(raw195)
    if (hashlib.sha256(raw195).hexdigest()!=NEURAL195_SHA or saved195["catalog"]!=hashlib.sha256(raw).hexdigest()
        or not set(saved195["train"])<=set(learn) or saved195["games"]!=700000):raise ValueError("Main checkpoint")
    parameters()
    panel=sum(roster(keys,learn),[]);lines=evolution_line_map(catalog);compiled={}
    def get(key):
        if key not in compiled:
            spec=pool[key];cards,err=compile_deck(spec["cards"],catalog)
            if err:raise ValueError("Invalid roster")
            compiled[key]=(cards,tuple(spec["energy_types"]))
        return compiled[key]
    rows=[];equivalence=0;worker=int(task)
    for opp,i,j,seed,offset in jobs(worker):
        a,ea=get(panel[i]);b,eb=get(panel[j]);rival=MODE_AGENTS[("strategic","planning")[opp]]
        args=(Neural195Direct,rival,(a,b),(ea,eb),lines,seed,offset,AuditedBattle,_state)
        old,fds,_=flat_play(*args,search=True)
        new,ds,capped=tree_play(args)
        if bool(fds)!=bool(ds):raise ValueError("First eligible state changed")
        if ds:
            f,t=fds[0],ds[0]
            vals=[sum(SCORE[x["outcome"]] for x in v)/DISCOVERY for v in f["discovery"]]
            if (f["ordinal"],f["kind"],f["legal"],f["chosen"],vals)!=(t["ordinal"],t["kind"],t["legal"],t["flat"],t["flat_means"]):
                raise ValueError("Frozen 350 search changed at matched first state")
        rows.append(dict(seed=seed,old=old,new=new,decisions=ds,capped=capped,
            flat_continuations=sum(d["simulations"] for d in fds)))
    Path(f"ismcts-{task}.json").write_text(json.dumps(dict(reference=NEURAL195_SHA,main_sha=MAIN_SHA,
        rule_sha=FROZEN_HASH,panel=panel,train=learn,rows=rows),allow_nan=False))
if __name__=="__main__":run(*sys.argv[1:])
