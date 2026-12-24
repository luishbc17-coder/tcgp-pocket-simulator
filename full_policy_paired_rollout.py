"""Reusable paired *full-policy* rollout harness.

The caller must supply an actual Battle checkpoint captured before a decision,
a legal intervention and the real agent. This module intentionally does not
claim that synthetic fixtures are real deck evidence.
"""
import copy


def paired_full_policy_rollout(checkpoint, intervention, policy_factory, *, max_turns=120):
    """Fork identical RNG state; intervene only on the candidate branch.

    The checkpoint must be at a legal in-turn decision point. Both branches
    end that turn after the intervention; subsequent turns use the full agent.
    This measures the intervention, not a complete within-turn policy rewrite.
    """
    if checkpoint.finished or not checkpoint._in_turn:
        raise ValueError("Checkpoint must be an active, unfinished turn")
    original_rng = checkpoint.rng.getstate()
    actor = checkpoint.current
    stay = copy.deepcopy(checkpoint)
    candidate = copy.deepcopy(checkpoint)
    intervention(candidate)
    if checkpoint.rng.getstate() != original_rng:
        raise AssertionError("Intervention mutated original RNG")
    if candidate.rng.getstate() != stay.rng.getstate():
        raise ValueError("Intervention consumed randomness; paired RNG not aligned")
    stay.end_turn()
    if candidate._in_turn:
        candidate.end_turn()

    def finish(battle):
        agent = policy_factory()
        turns = 0
        while not battle.finished and turns < max_turns:
            agent.play_turn(battle)
            turns += 1
        return {"finished": battle.finished, "winner": battle.winner,
                "points": [p.points for p in battle.players], "turns": turns}

    baseline = finish(stay)
    experimental = finish(candidate)
    return {"actor": actor, "baseline": baseline, "experimental": experimental,
            "paired_rng_at_fork": True,
            "complete": baseline["finished"] and experimental["finished"],
            "limitations": ["forced end of intervention turn",
                            "requires externally verified real-game checkpoint",
                            "not a competitive gain estimate by itself"]}
