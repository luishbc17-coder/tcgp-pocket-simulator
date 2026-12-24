"""Stage 41: prove battle-state cloning and independent RNG before counterfactual play.
Run with PYTHONPATH=.:tests:tools. This is a safety prerequisite, not a win-rate test.
"""
import copy
import json
from battle_engine import Battle
from benchmark_stage38_actionable_traces import deck

def run():
    battle=Battle(deck("a","mobility"),deck("b","pressure"),seed=134000,
                  energy_left=("water",),energy_right=("water",))
    before=copy.deepcopy(battle)
    a=copy.deepcopy(battle)
    b=copy.deepcopy(battle)
    assert a is not b and a.players[0] is not b.players[0]
    assert a.rng is not b.rng and a.rng is not battle.rng
    assert a.rng.getstate()==b.rng.getstate()==battle.rng.getstate()
    # Consume random draws on one branch; neither original nor other branch may move.
    baseline_rng=b.rng.getstate()
    original_rng=battle.rng.getstate()
    a.rng.random()
    assert b.rng.getstate()==baseline_rng
    assert battle.rng.getstate()==original_rng
    assert before.rng.getstate()==battle.rng.getstate()
    assert a.players[0].hand is not b.players[0].hand
    assert a.players[0].deck is not b.players[0].deck
    print(json.dumps({"checkpoint_clones":2,"independent_rng":True,
                      "independent_player_zones":True,
                      "next":"Find an actionable midgame state; execute different legal moves on clones, then compare paired rollouts.",
                      "limitation":"Opening-state cloning alone does not validate midgame replay or causal improvement."},indent=2))
if __name__=="__main__":
    run()
