"""Verify the opt-in rolling adapter against archived frozen benchmark traces."""
import hashlib,json,sys
from pathlib import Path
from tools.analysis409 import jobs,MAIN_SHA,NEURAL195_SHA,FROZEN_HASH,assert_frozen,panels,source_worker
from tools.analysis315 import REFERENCE
from ismcts_rolling_trial import rolling_trial_match,assert_rolling_parity

def run(path,task,smoke=False):
    from tools.prospective68 import eligible_decks,audit_registered_decks
    from gameplay_catalog import compile_deck,evolution_line_map
    from tools.parallel185 import valid
    from neural195 import parameters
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
    rows=[];worker=int(task)
    source=json.loads(Path(f"reference404/rolling404-{source_worker(worker)}.json").read_text())
    if (source["reference"]!=NEURAL195_SHA or source["main_sha"]!=MAIN_SHA or
        source["rule_sha"]!=FROZEN_HASH or source["panels"]!=panel or source["train"]!=learn):
        raise ValueError("Benchmark provenance")
    refs={r["seed"]:r for r in source["rows"]}
    for cohort,opp,i,j,seed,offset in jobs(worker):
        a,ea=get(panel[cohort][i]);b,eb=get(panel[cohort][j])
        ref=refs[seed]
        if ref["schedule"]!=[cohort,opp,i,j,seed,offset]:raise ValueError("Benchmark schedule")
        trial=rolling_trial_match(a,b,ea,eb,lines,seed=seed,opponent=("strategic","planning")[opp],offset=offset%4)
        assert_rolling_parity(trial,ref)
        d=trial["decisions"]
        if smoke:
            if len(d)>=2:
                print("PRE_FLIGHT_ROLLING_TRIAL_PARITY_OK",trial["simulations"]);return
            continue
        rows.append(dict(schedule=ref["schedule"],parity=True,roots=len(d),kinds=[x["kind"] for x in d],
            options=[len(x["legal"]) for x in d],suffix_changes=sum(x["suffix_changes"] for x in d),
            trial_rollouts=trial["simulations"],audited_rollouts=ref["simulations"],seconds=trial["elapsed_seconds"]))
    if smoke:raise ValueError("No multi-root smoke match")
    Path(f"trial409-{task}.json").write_text(json.dumps(dict(reference=NEURAL195_SHA,main_sha=MAIN_SHA,
        rule_sha=FROZEN_HASH,panels=panel,train=learn,rows=rows),allow_nan=False))
if __name__=="__main__":run(sys.argv[1],sys.argv[2],len(sys.argv)>3 and sys.argv[3]=="--smoke")
