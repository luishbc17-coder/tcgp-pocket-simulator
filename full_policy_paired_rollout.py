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
                "points": [p.points for p in battle.players], "turns": turns,
                "remaining_energy": [sum(len(mon.energy) for mon in p.all_in_play())
                                     for p in battle.players]}

    baseline = finish(stay)
    experimental = finish(candidate)
    return {"actor": actor, "baseline": baseline, "experimental": experimental,
            "paired_rng_at_fork": True,
            "complete": baseline["finished"] and experimental["finished"],
            "limitations": ["forced end of intervention turn",
                            "requires externally verified real-game checkpoint",
                            "not a competitive gain estimate by itself"]}


def paired_within_turn_rollout(checkpoint, intervention, resume_turn, policy_factory, *, max_turns=120):
    """Compare branches with the same RNG and a supplied *in-turn* policy.

    Unlike paired_full_policy_rollout, this does not silently skip remaining
    actions in the decision turn. The caller must provide a resume_turn
    callback that operates on an already-started turn, finishes it, and
    preserves the normal policy's remaining legal actions.
    """
    if checkpoint.finished or not checkpoint._in_turn:
        raise ValueError("Checkpoint must be an active, unfinished turn")
    if not callable(intervention):
        raise TypeError("A callable legal intervention is required")
    if not callable(resume_turn):
        raise TypeError("An explicit within-turn policy callback is required")
    if not callable(policy_factory):
        raise TypeError("A callable policy factory is required")
    actor = checkpoint.current
    original_rng = checkpoint.rng.getstate()
    baseline = copy.deepcopy(checkpoint)
    candidate = copy.deepcopy(checkpoint)
    intervention(candidate)
    if candidate.finished or not candidate._in_turn:
        raise ValueError("Intervention must leave an active turn for policy continuation")
    if checkpoint.rng.getstate() != original_rng:
        raise AssertionError("Intervention mutated original RNG")
    if baseline.rng.getstate() != candidate.rng.getstate():
        raise ValueError("Intervention consumed randomness; paired RNG not aligned")

    def finish(battle):
        resume_turn(battle)
        if battle._in_turn:
            raise RuntimeError("Within-turn policy must finish the active turn")
        if not battle.finished and battle.current == actor and battle._in_turn:
            raise RuntimeError("Within-turn continuation did not advance")
        agent = policy_factory()
        turns = 0
        while not battle.finished and turns < max_turns:
            agent.play_turn(battle)
            turns += 1
        return {"finished": battle.finished, "winner": battle.winner,
                "points": [p.points for p in battle.players], "turns": turns,
                "remaining_energy": [sum(len(mon.energy) for mon in p.all_in_play())
                                     for p in battle.players]}

    stay = finish(baseline)
    retreat = finish(candidate)
    if checkpoint.rng.getstate() != original_rng:
        raise AssertionError("Paired continuation mutated original checkpoint RNG")
    return {"actor": actor, "baseline": stay, "experimental": retreat,
            "paired_rng_at_fork": True,
            "complete": stay["finished"] and retreat["finished"],
            "forced_end_of_intervention_turn": False,
            "limitations": ["requires validated within-turn policy callback",
                            "not a competitive gain estimate by itself"]}
