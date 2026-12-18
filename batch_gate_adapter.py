"""Adapter for existing batch_runner round_outcomes.

Same seed/seat/first-player schedule is a matched *design*, not a guarantee
that battle RNG trajectories stay identical after different agent decisions.
Use the report as a screening diagnostic, never as causal proof of skill.
"""
from paired_gate import paired_report


def batch_to_rows(baseline, candidate, matchup, *, seed, round_offset=0):
    if type(seed) is not int or type(round_offset) is not int or round_offset < 0:
        raise ValueError("Invalid seed/offset")
    if type(matchup) is not str or not matchup:
        raise ValueError("Invalid matchup")
    for batch in (baseline, candidate):
        if batch.get("failed") or batch.get("not_attempted"):
            raise ValueError("Incomplete or failed batch")
        if batch.get("seed") != seed:
            raise ValueError("Seed mismatch")
        outcomes = batch.get("round_outcomes")
        if not isinstance(outcomes, list) or not outcomes:
            raise ValueError("Missing per-round outcomes")
        if len(outcomes) != batch.get("completed"):
            raise ValueError("Outcome count mismatch")
    a, b = baseline["round_outcomes"], candidate["round_outcomes"]
    if len(a) != len(b):
        raise ValueError("Batch sizes differ")
    if baseline.get("agent_modes") is None or candidate.get("agent_modes") is None:
        raise ValueError("Missing policy identities")
    score = {"left": 1, "right": 0, "draw": 0.5}
    rows = []
    for i, (old, new) in enumerate(zip(a, b)):
        if old not in score or new not in score:
            raise ValueError("Unknown outcome")
        round_index = round_offset + i
        left_side = 1 if (round_index // 2) % 2 else 0
        rows.append(dict(matchup=matchup, seed=seed + round_index,
                         side=left_side, baseline=score[old],
                         candidate=score[new]))
    return rows


def screen_batches(pairs, **gate_kwargs):
    """pairs: iterable of (baseline_batch, candidate_batch, matchup, seed).

    The existing batch runner controls seat alternation. This adapter refuses
    incomplete games and produces a screening result with explicit caveat.
    """
    rows = []
    for baseline, candidate, matchup, seed in pairs:
        rows.extend(batch_to_rows(baseline, candidate, matchup, seed=seed))
    report = paired_report(rows, **gate_kwargs)
    report["evidence_level"] = "simulation_screening_not_causal"
    report["production_ready"] = False
    report["note"] = ("Matched seeds and seats; policy divergence changes random "
                      "number consumption. Independently rerun and validate "
                      "engine coverage before promoting a policy.")
    return report
