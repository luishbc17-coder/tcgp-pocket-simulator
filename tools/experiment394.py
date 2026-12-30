"""Paired root/suffix search with independent action audits."""
import hashlib,json,sys
from pathlib import Path
from tools.analysis394 import jobs,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH,assert_frozen,panels
from tools.analysis315 import REFERENCE
from tools.guarded379 import run as frozen_run
from ismcts_trial import trial_match,assert_parity

def run(path,task,smoke=False):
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
    panel=panels(keys,learn);lines=evolution_line_map(catalog);compiled={}
    def get(key):
        if key not in compiled:
            spec=pool[key];cards,err=compile_deck(spec["cards"],catalog)
            if err:raise ValueError("Invalid roster")
            compiled[key]=(cards,tuple(spec["energy_types"]))
        return compiled[key]
    rows=[];equivalence=0;worker=int(task)
    for cohort,opp,i,j,seed,offset in jobs(worker):
        a,ea=get(panel[cohort][i]);b,eb=get(panel[cohort][j]);rival=MODE_AGENTS[("strategic","planning")[opp]]
        args=(Neural195Direct,rival,(a,b),(ea,eb),lines,seed+(500_000 if smoke else 0),offset,AuditedBattle,_state)
        trial=trial_match(a,b,ea,eb,lines,seed=args[5],opponent=("strategic","planning")[opp],offset=offset%4)
        offline=frozen_run(args)
        assert_parity(trial,offline)
        d=trial["decision"]
        if smoke:
            if d is not None:
                print("PRE_FLIGHT_TRIAL_PARITY_OK",trial["simulations"]);return
            continue
        rows.append(dict(schedule=[cohort,opp,i,j,seed,offset],parity=True,eligible=d is not None,
            options=len(d["legal"]) if d else 0,kind=d["kind"] if d else None,
            changed_root=int(d["root"]!=d["flat"]) if d else 0,
            suffix_changes=d["actual_suffix_changes"] if d else 0,trial_rollouts=trial["simulations"],
            oracle_rollouts=offline["simulations"],seconds=trial["elapsed_seconds"]))
    if smoke:raise ValueError("No eligible smoke anchor")
    Path(f"trial394-{task}.json").write_text(json.dumps(dict(reference=NEURAL195_SHA,main_sha=MAIN_SHA,
        rule_sha=FROZEN_HASH,panels=panel,train=learn,rows=rows),allow_nan=False))
if __name__=="__main__":run(sys.argv[1],sys.argv[2],len(sys.argv)>3 and sys.argv[3]=="--smoke")
