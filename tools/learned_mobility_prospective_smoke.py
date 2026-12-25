"""Paired complete games from identical seeded synthetic battle fixtures.

This is an integration smoke benchmark, not tournament holdout evidence.
"""
import json
from pathlib import Path
from battle_engine import RuleAgent
from learned_mobility_agent import LearnedMobilityAgent
from tools.stages45_48_counterfactual_batch import checkpoint


def compare(learned, *, start=310000, scan=600, target=24, max_turns=120):
    rows = []
    for seed in range(start, start + scan):
        if len(rows) >= target:
            break
        scenario = (("mobility", "pressure", 4), ("pressure", "mobility", 6),
                    ("mobility", "mobility", 8))[seed % 3]
        found = checkpoint(seed, scenario[2], scenario[0], scenario[1])
        if found is None:
            continue
        import copy
        battle, _ = found
        base = copy.deepcopy(battle)
        candidate = copy.deepcopy(battle)
        if base.rng.getstate() != candidate.rng.getstate():
            raise AssertionError("Unpaired RNG at fork")
        actor = base.current
        baseline_agent = RuleAgent()
        learned_agent = LearnedMobilityAgent(learned)
        # Resume the existing turn with the same policy; learned policy starts next turn.
        baseline_agent.play_turn(base, already_started=True)
        baseline_agent.play_turn(candidate, already_started=True)
        turns = 0
        while not base.finished and turns < max_turns:
            baseline_agent.play_turn(base)
            turns += 1
        candidate_turns = 0
        while not candidate.finished and candidate_turns < max_turns:
            learned_agent.play_turn(candidate)
            candidate_turns += 1
        if not base.finished or not candidate.finished:
            continue
        rows.append({"seed": seed, "actor": actor,
                     "baseline_winner": base.winner, "candidate_winner": candidate.winner,
                     "baseline_points": [p.points for p in base.players],
                     "candidate_points": [p.points for p in candidate.players],
                     "baseline_turns": turns, "candidate_turns": candidate_turns,
                     "mobility_opportunities": learned_agent.mobility_opportunities,
                     "mobility_retreats": learned_agent.mobility_retreats})
    if len(rows) < target:
        raise AssertionError(f"Only {len(rows)}/{target} completed paired games")
    return {"paired_games": len(rows), "net_win_changes": sum(
        (r["candidate_winner"] == r["actor"]) -
        (r["baseline_winner"] == r["actor"]) for r in rows),
        "rows": rows, "reserved_decks": False, "reserved_seeds": True,
        "production_promoted": False,
        "limitations": ["synthetic fixture decks", "not competitive holdout"]}


def main():
    root = Path("reports")
    learned = json.loads((root / "experimental_mobility_learned_weights.json").read_text())
    result = compare(learned)
    (root / "learned_mobility_prospective_smoke.json").write_text(
        json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}))


if __name__ == "__main__":
    main()
