"""Stages 45-48: varied checkpoint, legal bench choices, attack-aware continuations,
and outcome sensitivity. Diagnostic only; no default AI changes.
"""
import copy
import json
from collections import Counter
from battle_engine import Battle, RuleAgent
from benchmark_stage38_actionable_traces import deck
from stage43_paired_fork_rollout import continue_game

def checkpoint(seed, turn, left_style, right_style):
    b=Battle(deck("a",left_style),deck("b",right_style),seed=seed,
             energy_left=("water",),energy_right=("water",))
    for _ in range(turn):
        if b.finished:return None
        RuleAgent().play_turn(b)
    if b.finished:return None
    b.begin_turn()
    p=b.players[b.current]
    if not p.active or p.retreated or not p.active.can_retreat:return None
    cost=b.retreat_cost(p.active,p.bench,p.retreat_discount,b.stadium)
    if len(p.active.energy)<cost or not p.bench:return None
    return b,cost

def finish_current_turn(b):
    p=b.players[b.current]
    if p.active and b.players[1-b.current].active:
        attacks=[a for a in b.available_attacks(p.active,p.all_in_play())
                 if b.can_pay_energy(p.active,a,b.players[1-b.current].active)]
        if attacks and p.active.can_attack:
            b.attack(attacks[0])
            if b._in_turn:b.end_turn()
            return "attack"
    b.end_turn()
    return "pass"

def run(start=133000,scan=100,target=20):
    counters=Counter()
    examples=[]
    strata=Counter()
    for style_left,style_right in (("mobility","mobility"),("mobility","pressure"),("pressure","mobility")):
        for turn in (4,6,8,10):
            for seed in range(start,start+scan):
                if counters["paired"]>=target*12:break
                if strata[(style_left,style_right,turn)]>=max(1,target//12):continue
                found=checkpoint(seed,turn,style_left,style_right)
                if found is None:continue
                original,cost=found
                who=original.current
                stay=copy.deepcopy(original)
                stay_action=finish_current_turn(stay)
                a=continue_game(stay)
                if not a["finished"]:
                    counters["incomplete"]+=1
                    continue
                for index in range(len(original.players[who].bench)):
                    retreat=copy.deepcopy(original)
                    incoming=retreat.players[who].bench[index].card.id
                    retreat.retreat(retreat.players[who].bench[index])
                    retreat_action=finish_current_turn(retreat)
                    b=continue_game(retreat)
                    if not b["finished"]:
                        counters["incomplete"]+=1
                        continue
                    assert original._in_turn and original.rng.getstate()!=None
                    effect=("same_winner" if a["winner"]==b["winner"] else
                            "retreat_improved" if b["winner"]==who else
                            "retreat_worsened" if a["winner"]==who else "other")
                    counters[effect]+=1
                    counters["paired"]+=1
                    strata[(style_left,style_right,turn)]+=1
                    counters["attack_in_stay"]+=int(stay_action=="attack")
                    counters["attack_in_retreat"]+=int(retreat_action=="attack")
                    if len(examples)<12:
                        examples.append({"seed":seed,"turn":turn,"styles":[style_left,style_right],
                                         "bench_index":index,"incoming":incoming,"cost":cost,
                                         "effect":effect,"stay_action":stay_action,
                                         "retreat_action":retreat_action,
                                         "stay":a,"retreat":b})
                    if strata[(style_left,style_right,turn)]>=max(1,target//12):break
            if counters["paired"]>=target*12:break
        if counters["paired"]>=target*12:break
    assert counters["paired"]>=5,"Too few paired continuations"
    assert len(strata)>=3,"Insufficient checkpoint diversity"
    print(json.dumps({"counts":dict(counters),"strata":{str(k):v for k,v in strata.items()},"examples":examples,
                      "limitations":["synthetic decks","forced first available attack or pass",
                                     "not a full within-turn policy","not a competitive win-rate estimate"],
                      "policy_improvement_proven":False},indent=2))
if __name__=="__main__":run()
