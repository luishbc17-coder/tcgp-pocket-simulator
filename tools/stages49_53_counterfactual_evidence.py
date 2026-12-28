"""Stages 49-53: broader paired evidence, deterministic reproducibility,
margin/duration sensitivity, stratified reporting, and regression assertions.
Diagnostic only. No policy change and no inferred competitive win rate.
"""
import copy
import json
from pathlib import Path
from collections import Counter, defaultdict
from stages45_48_counterfactual_batch import checkpoint, finish_current_turn
from stage43_paired_fork_rollout import continue_game

STYLES=(("mobility","mobility"),("mobility","pressure"),("pressure","mobility"))
TURNS=(4,6,8,10)

def measure(start=133000, scan=300, per_stratum=5):
    summary=Counter()
    strata=defaultdict(Counter)
    examples=[]
    for left,right in STYLES:
        for turn in TURNS:
            key=f"{left}_vs_{right}_turn_{turn}"
            for seed in range(start,start+scan):
                if strata[key]["pairs"]>=per_stratum:break
                found=checkpoint(seed,turn,left,right)
                if found is None:continue
                original,cost=found
                who=original.current
                stay=copy.deepcopy(original)
                stay_action=finish_current_turn(stay)
                a=continue_game(stay)
                if not a["finished"]:
                    strata[key]["incomplete"]+=1
                    continue
                for index in range(len(original.players[who].bench)):
                    if strata[key]["pairs"]>=per_stratum:break
                    fork=copy.deepcopy(original)
                    target=fork.players[who].bench[index].card.id
                    fork.retreat(fork.players[who].bench[index])
                    action=finish_current_turn(fork)
                    b=continue_game(fork)
                    if not b["finished"]:
                        strata[key]["incomplete"]+=1
                        continue
                    assert original._in_turn
                    effect=("same_winner" if a["winner"]==b["winner"] else
                            "retreat_improved" if b["winner"]==who else
                            "retreat_worsened" if a["winner"]==who else "other")
                    margin_a=a["points"][who]-a["points"][1-who]
                    margin_b=b["points"][who]-b["points"][1-who]
                    margin_delta=margin_b-margin_a
                    duration_delta=b["additional_turns"]-a["additional_turns"]
                    for counts in (summary,strata[key]):
                        counts["pairs"]+=1
                        counts[effect]+=1
                        counts["margin_improved"]+=int(margin_delta>0)
                        counts["margin_worsened"]+=int(margin_delta<0)
                        counts["margin_unchanged"]+=int(margin_delta==0)
                        counts["duration_changed"]+=int(duration_delta!=0)
                        counts["stay_attack"]+=int(stay_action=="attack")
                        counts["retreat_attack"]+=int(action=="attack")
                    if len(examples)<20 or effect!="same_winner":
                        examples.append({"seed":seed,"stratum":key,"target":target,
                                         "retreat_cost":cost,"effect":effect,
                                         "margin_delta":margin_delta,
                                         "duration_delta":duration_delta,
                                         "stay_action":stay_action,"retreat_action":action})
    assert len(strata)==12,"All twelve strata must be represented"
    assert all(strata[k]["pairs"]>=per_stratum for k in strata),"Missing stratum sample"
    assert summary["pairs"]==12*per_stratum,"Unexpected sample count"
    assert sum(summary[x] for x in ("same_winner","retreat_improved","retreat_worsened","other"))==summary["pairs"]
    assert sum(summary[x] for x in ("margin_improved","margin_worsened","margin_unchanged"))==summary["pairs"]
    return {"summary":dict(summary),"strata":{k:dict(v) for k,v in strata.items()},
            "examples":examples,"scanned_seeds_per_stratum":scan,
            "limitations":["synthetic decks","first available attack or pass",
                           "not full within-turn agent","no production-policy win-rate claim"],
            "policy_improvement_proven":False}

def main():
    first=measure()
    second=measure()
    assert first==second,"Non-deterministic paired results"
    output=Path("reports/stages49_53_counterfactual.json")
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(first,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(first,indent=2))
    print("DETERMINISM_CHECK_PASSED")
if __name__=="__main__":main()
