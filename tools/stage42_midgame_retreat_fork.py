"""Stage 42: branch one real midgame checkpoint into legal retreat vs stay.
This validates causal isolation, not tactical superiority or competitive gain.
"""
import copy
import json
from battle_engine import Battle, RuleAgent
from benchmark_stage38_actionable_traces import deck

def checkpoint():
    for seed in range(133000,133200):
        battle=Battle(deck("a","mobility"),deck("b","mobility"),seed=seed,
                      energy_left=("water",),energy_right=("water",))
        for _ in range(6):
            if battle.finished: break
            RuleAgent().play_turn(battle)
        if battle.finished: continue
        battle.begin_turn()
        p=battle.players[battle.current]
        if p.active and p.bench and p.active.can_retreat and not p.retreated:
            cost=battle.retreat_cost(p.active,p.bench,p.retreat_discount,battle.stadium)
            if len(p.active.energy)>=cost:
                return seed,battle,cost
    raise AssertionError("No legal retreat checkpoint in scanned seeds")

def run():
    seed,original,cost=checkpoint()
    stay=copy.deepcopy(original)
    retreat=copy.deepcopy(original)
    who=original.current
    before_rng=original.rng.getstate()
    original_log=tuple(original.log)
    original_active=original.players[who].active.card.id
    incoming=retreat.players[who].bench[0]
    incoming_id=incoming.card.id
    retreat.retreat(incoming)
    assert retreat.players[who].active.card.id==incoming_id
    assert stay.players[who].active.card.id==original_active
    assert original.players[who].active.card.id==original_active
    assert retreat.players[who].retreated and not stay.players[who].retreated
    assert original.rng.getstate()==before_rng==stay.rng.getstate()==retreat.rng.getstate()
    assert tuple(original.log)==original_log
    assert retreat.players[who].active is not original.players[who].active
    # End both branches independently; different decisions need not change RNG.
    stay.end_turn()
    retreat.end_turn()
    assert tuple(original.log)==original_log
    assert original._in_turn
    print(json.dumps({"seed":seed,"checkpoint_after_completed_turns":6,
        "retreat_energy_cost":cost,"stay_active":original_active,
        "retreat_active":incoming_id,"independent_branches":True,
        "original_unchanged":True,"full_rollout_compared":False,
        "competitive_gain_claimed":False},indent=2))
if __name__=="__main__":run()
