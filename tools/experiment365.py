"""Audit an existing builder's bounded swap selector, without altering production."""
from collections import Counter
from pathlib import Path
import hashlib,json,sys
from tools.deckrank365 import (schedule,key,select,OPENING,OPENING_TRIALS,
                               START,MAX_CANDIDATES,RUNNER_BLOB,git_blob,MODES)
from tools.analysis335 import roster,MAIN_SHA,NEURAL195_SHA,REFERENCE

def run(path,task,smoke=False):
    runner=git_blob(Path("batch_runner.py").read_bytes())
    if runner!=RUNNER_BLOB:raise ValueError("Incorrect production executor")
    from tools.prospective68 import eligible_decks,audit_registered_decks
    from gameplay_catalog import compile_deck,evolution_line_map
    from deck_lab import _indexes,_compiler,_structure,_swap_variants,_scenarios,_SWAP_MARGIN_WINS
    from batch_runner import run_technical_batch, MODE_AGENTS
    if not set(MODES)<=set(MODE_AGENTS):raise ValueError("Missing required policy")
    from neural195 import parameters
    w=int(task);raw=Path(path).read_bytes();catalog=json.loads(raw)
    decks,pool=eligible_decks(),{}
    for name,info in audit_registered_decks(catalog,12,diverse=True)["decks"].items():
        if info["eligible"]:pool.setdefault(info["signature"],decks[name])
    keys=sorted(pool,key=lambda s:hashlib.sha256(s.encode()).digest())
    savedraw=Path("memory/models/candidate215.json").read_bytes();saved=json.loads(savedraw)
    learn=saved["train"];sha=hashlib.sha256(raw).hexdigest()
    if (len(keys)<328 or hashlib.sha256(savedraw).hexdigest()!=REFERENCE
        or saved["games"]!=2000000 or saved["catalog"]!=sha
        or learn!=keys[:16]+keys[144:192]+keys[248:280]):
        raise ValueError("Roster provenance")
    raw195=Path("candidate195.json").read_bytes();saved195=json.loads(raw195)
    if (hashlib.sha256(raw195).hexdigest()!=NEURAL195_SHA or saved195["catalog"]!=sha
        or not set(saved195["train"])<=set(learn) or saved195["games"]!=700000):
        raise ValueError("Policy provenance")
    parameters()
    parents,rivals=roster(keys,learn)
    line=evolution_line_map(catalog)
    index,gameplay=_indexes(catalog,catalog);get=_compiler(index,gameplay)
    known=[c for cid in sorted(index) for c in [get(cid)[0]] if c]
    parent=pool[parents[w]];counts=parent["cards"];energy=tuple(parent["energy_types"])
    fixed={cid:n for cid,n in counts.items() if get(cid)[0] is not None and get(cid)[0].kind=="pokemon"}
    if any(get(cid)[0] is None for cid in counts):raise ValueError("Uncompiled parent")
    order=sorted(Counter(counts).elements())
    variants=[dict(changes=[],counts=counts,order=order)]
    legal=[]
    for changes,variation,new_order in _swap_variants(counts,fixed,get,known):
        if _structure(variation,energy,get,line,fixed):
            if any(variation.get(c,0)!=n for c,n in fixed.items()):
                raise ValueError("Protected composition changed")
            if variation!=counts and variation not in [v["counts"] for v in legal]:
                legal.append(dict(changes=changes,counts=variation,order=new_order))
    variants.extend(legal[:MAX_CANDIDATES-1])
    opponents={}
    for _,r,_,_ in schedule(w,"screen")+schedule(w,"confirm"):
        if r not in opponents:
            spec=pool[rivals[r]];compiled,err=compile_deck(dict(sorted(spec["cards"].items())),catalog)
            if err:raise ValueError("Invalid rival")
            opponents[r]=(compiled,tuple(spec["energy_types"]))
    def games_for(candidate,stage):
        cards=[get(cid)[0] for cid in candidate["order"]]
        if Counter(candidate["order"])!=Counter(candidate["counts"]):raise ValueError("Variant order mismatch")
        results={}
        plan=schedule(w,stage)
        if smoke:
            plan=[(m,r,s+800_000,4) for m,r,s,n in plan if r==plan[0][1]]
            if {m for m,_,_,_ in plan}!=set(MODES):raise ValueError("Preflight policy coverage")
        for mode,r,seed,n in plan:
            target,zone=opponents[r]
            report=run_technical_batch(cards,target,energy,zone,line_map=line,games=n,seed=seed,
                                       keep_replay=False,collect_details=False,collect_outcomes=True,
                                       agent_mode=mode)
            if report["failed"] or report["completed"]!=n or len(report["round_outcomes"])!=n:
                raise ValueError(f"Invalid batch: {mode}/{r}/{seed} {report['errors']}")
            results[key(mode,r,seed,n)]=report["round_outcomes"]
        return results
    if smoke:
        for v in variants[:2]:
            games_for(v,"screen")
            metrics=_scenarios([get(cid)[0] for cid in sorted(v["order"])],energy,line,4,START+900_000)
            if metrics["failed"] or metrics["completed"]!=4:raise ValueError("Preflight opening failures")
        print("PRE_FLIGHT_OK", len(variants), runner)
        return
    screen=[games_for(v,"screen") for v in variants]
    picked=select(screen,margin=_SWAP_MARGIN_WINS)
    chosen=sorted({0,picked["old"],picked["robust"]});confirm={};opening={}
    for i in chosen:
        confirm[str(i)]=games_for(variants[i],"confirm")
        # Existing passive opening diagnostic, same new seed and seating schedule.
        v=variants[i]
        metrics=_scenarios([get(cid)[0] for cid in sorted(v["order"])],energy,line,
                           OPENING_TRIALS,START+w*1_000_000+400_000)
        if metrics["failed"] or metrics["completed"]!=OPENING_TRIALS:raise ValueError("Opening failures")
        opening[str(i)]={k:metrics[k] for k in OPENING}
    row=dict(worker=w,main_sha=MAIN_SHA,reference=NEURAL195_SHA,archive=REFERENCE,catalog=sha,runner=runner,
             parents=parents,rivals=rivals,train=learn,variants=variants,eligible_variants=len(legal),
             fixed=fixed,energy=energy,screen=screen,chosen={k:picked[k] for k in ("old","robust")},
             confirm=confirm,opening=opening)
    Path(f"deckrank-{w}.json").write_text(json.dumps(row,allow_nan=False))

if __name__=="__main__":
    if len(sys.argv) not in (3,4) or len(sys.argv)==4 and sys.argv[3]!="--smoke":raise SystemExit("usage: path worker [--smoke]")
    run(sys.argv[1],sys.argv[2],len(sys.argv)==4)
