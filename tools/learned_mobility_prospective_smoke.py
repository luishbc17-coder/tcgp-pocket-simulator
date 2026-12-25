"""Paired complete games from identical seeded synthetic battle fixtures.

This is an integration smoke benchmark, not tournament holdout evidence.
"""
import json
import copy
from pathlib import Path
from battle_engine import RuleAgent
from learned_mobility_agent import LearnedMobilityAgent
from tools.stages45_48_counterfactual_batch import checkpoint
from tools.diagnose_learned_mobility_losses import diagnose_sweep


def compare(learned, *, start=410000, scan=1200, target=24, max_turns=120, retreat_margin=0.0):
    rows = []
    for seed in range(start, start + scan):
        if len(rows) >= target:
            break
        scenario = (("mobility", "pressure", 4), ("pressure", "mobility", 6),
                    ("mobility", "mobility", 8))[seed % 3]
        found = checkpoint(seed, scenario[2], scenario[0], scenario[1])
        if found is None:
            continue
        battle, _ = found
        base = copy.deepcopy(battle)
        candidate = copy.deepcopy(battle)
        if base.rng.getstate() != candidate.rng.getstate():
            raise AssertionError("Unpaired RNG at fork")
        actor = base.current
        baseline_agent = RuleAgent()
        learned_agent = LearnedMobilityAgent(learned, retreat_margin=retreat_margin)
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
                     "scenario": f"{scenario[0]}_vs_{scenario[1]}_turn_{scenario[2]}",
                     "baseline_winner": base.winner, "candidate_winner": candidate.winner,
                     "baseline_points": [p.points for p in base.players],
                     "candidate_points": [p.points for p in candidate.players],
                     "baseline_turns": turns, "candidate_turns": candidate_turns,
                     "mobility_opportunities": learned_agent.mobility_opportunities,
                     "mobility_retreats": learned_agent.mobility_retreats,
                     "mobility_trace": learned_agent.mobility_trace,
                     "baseline_point_margin": base.players[actor].points - base.players[1-actor].points,
                     "candidate_point_margin": candidate.players[actor].points - candidate.players[1-actor].points})
    if len(rows) < target:
        raise AssertionError(f"Only {len(rows)}/{target} completed paired games")
    return {"paired_games": len(rows), "retreat_margin": retreat_margin,
        "decision_opportunities": sum(r["mobility_opportunities"] for r in rows),
        "candidate_retreats": sum(r["mobility_retreats"] for r in rows),
        "changed_winners": sum(r["baseline_winner"] != r["candidate_winner"] for r in rows),
        "improved_games": sum(r["candidate_winner"] == r["actor"] and r["baseline_winner"] != r["actor"] for r in rows),
        "worsened_games": sum(r["candidate_winner"] != r["actor"] and r["baseline_winner"] == r["actor"] for r in rows),
        "by_scenario": {scenario: {"games": sum(r["scenario"] == scenario for r in rows),
                                  "net_win_changes": sum((r["candidate_winner"] == r["actor"]) - (r["baseline_winner"] == r["actor"]) for r in rows if r["scenario"] == scenario),
                                  "retreats": sum(r["mobility_retreats"] for r in rows if r["scenario"] == scenario)}
                        for scenario in sorted({r["scenario"] for r in rows})},
        "mean_point_margin_delta": sum(r["candidate_point_margin"] - r["baseline_point_margin"] for r in rows) / len(rows),
        "net_win_changes": sum(
        (r["candidate_winner"] == r["actor"]) -
        (r["baseline_winner"] == r["actor"]) for r in rows),
        "rows": rows, "reserved_decks": False, "reserved_seeds": True,
        "production_promoted": False,
        "limitations": ["synthetic fixture decks", "not competitive holdout"]}


def main():
    root = Path("reports")
    learned = json.loads((root / "experimental_mobility_learned_weights.json").read_text())
    results = [compare(learned, retreat_margin=margin) for margin in (0.0, 0.05, 0.15, 0.30)]
    (root / "learned_mobility_prospective_smoke.json").write_text(
        json.dumps({"sweep": results, "diagnostic_only": True}, indent=2) + "\n")
    (root / "learned_mobility_loss_diagnostics.json").write_text(
        json.dumps(diagnose_sweep(results), indent=2) + "\n")
    for result in results:
        print(json.dumps({k: v for k, v in result.items() if k != "rows"}))


if __name__ == "__main__":
    main()
