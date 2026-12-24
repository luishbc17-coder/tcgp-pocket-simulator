"""Stage 43: paired rollouts after a same-state retreat/stay fork.
Important: this is a synthetic fixture and a forced end-of-turn intervention,
not a full within-turn policy evaluation or evidence of competitive gain.
"""
import copy
import json
from battle_engine import RuleAgent
from stage42_midgame_retreat_fork import checkpoint

def continue_game(battle, max_turns=120):
    agent=RuleAgent()
    steps=0
    while not battle.finished and steps<max_turns:
        agent.play_turn(battle)
        steps+=1
    return {"winner":battle.winner,"finished":battle.finished,
            "additional_turns":steps,"total_turns":battle.turn,
            "points":[p.points for p in battle.players],
            "remaining_energy":[sum(len(mon.energy) for mon in p.all_in_play()) for p in battle.players]}

def run():
    seed,original,cost=checkpoint()
    who=original.current
    stay=copy.deepcopy(original)
    retreat=copy.deepcopy(original)
    retreat_target=retreat.players[who].bench[0].card.id
    retreat.retreat(retreat.players[who].bench[0])
    assert stay.rng.getstate()==retreat.rng.getstate()
    # Both actions are followed by an explicit end turn; no attack/attachment
    # on either branch, so this tests the isolated mobility intervention.
    stay.end_turn()
    retreat.end_turn()
    left=continue_game(stay)
    right=continue_game(retreat)
    assert original._in_turn and not original.finished
    assert original.players[who].active.card.id!=retreat_target
    assert left["finished"] and right["finished"], "Incomplete rollout; increase bounded horizon"
    report={"seed":seed,"player":who,"retreat_cost":cost,
            "retreat_target":retreat_target,"stay":left,"retreat":right,
            "same_initial_rng":True,"original_unchanged":True,
            "forced_end_turn":True,"synthetic_fixture":True,
            "policy_improvement_proven":False}
    print(json.dumps(report,indent=2))
if __name__=="__main__":run()
