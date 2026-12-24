"""Stage 44: bounded multi-seed paired mobility intervention diagnostic.
Synthetic decks; end-turn forced in both branches; no production policy change.
"""
import copy
import json
from collections import Counter
from battle_engine import Battle, RuleAgent
from benchmark_stage38_actionable_traces import deck
from stage43_paired_fork_rollout import continue_game

def checkpoint(seed):
    battle=Battle(deck("a","mobility"),deck("b","mobility"),seed=seed,
                  energy_left=("water",),energy_right=("water",))
    for _ in range(6):
        if battle.finished:return None
        RuleAgent().play_turn(battle)
    if battle.finished:return None
    battle.begin_turn()
    p=battle.players[battle.current]
    if not p.active or not p.bench or p.retreated or not p.active.can_retreat:
        return None
    cost=battle.retreat_cost(p.active,p.bench,p.retreat_discount,battle.stadium)
    if len(p.active.energy)<cost:return None
    return battle,cost

def run(start=133000,scan=200,target=20):
    counts=Counter()
    samples=[]
    for seed in range(start,start+scan):
        if len(samples)>=target:break
        found=checkpoint(seed)
        if found is None:
            counts["no_legal_fork"]+=1
            continue
        original,cost=found
        who=original.current
        stay=copy.deepcopy(original)
        retreat=copy.deepcopy(original)
        retreat.retreat(retreat.players[who].bench[0])
        assert stay.rng.getstate()==retreat.rng.getstate()==original.rng.getstate()
        stay.end_turn()
        retreat.end_turn()
        a=continue_game(stay)
        b=continue_game(retreat)
        if not a["finished"] or not b["finished"]:
            counts["incomplete"]+=1
            continue
        if a["winner"]==b["winner"]:
            effect="same_winner"
        elif b["winner"]==who:
            effect="retreat_improved"
        elif a["winner"]==who:
            effect="retreat_worsened"
        else:
            effect="different_nonwinning_outcome"
        counts[effect]+=1
        samples.append({"seed":seed,"player":who,"retreat_cost":cost,
                        "effect":effect,"stay":a,"retreat":b})
        assert original._in_turn
    assert len(samples)>=5,"Insufficient actionable checkpoints"
    report={"scanned":scan,"completed_pairs":len(samples),
            "counts":dict(counts),"examples":samples[:10],
            "forced_end_turn":True,"synthetic_fixture":True,
            "policy_improvement_proven":False}
    print(json.dumps(report,indent=2))
if __name__=="__main__":run()
