"""Run deterministic paired continuations using full RuleAgent turns.

This is an intermediate engine-generated synthetic-deck fixture. It is NOT
evidence from verified tournament decks and does not promote the policy.
"""
import json
from pathlib import Path
from battle_engine import RuleAgent
from tools.stages45_48_counterfactual_batch import checkpoint
from full_policy_paired_rollout import paired_full_policy_rollout


def measure(start=133000, scan=240, target=24):
    records = []
    for seed in range(start, start + scan):
        if len(records) >= target:
            break
        scenario = (("mobility", "pressure", 4), ("pressure", "mobility", 6),
                    ("mobility", "mobility", 8))[len(records) % 3]
        left_style, right_style, turn = scenario
        found = checkpoint(seed, turn, left_style, right_style)
        if found is None:
            continue
        battle, cost = found
        actor = battle.current
        incoming = battle.players[actor].bench[0].card.id
        def retreat(candidate):
            candidate.retreat(candidate.players[actor].bench[0])
        result = paired_full_policy_rollout(battle, retreat, RuleAgent)
        if not result["complete"]:
            continue
        a, b = result["baseline"], result["experimental"]
        records.append({
            "seed": seed, "actor": actor, "retreat_cost": cost,
            "scenario": f"{left_style}_vs_{right_style}_turn_{turn}",
            "incoming": incoming, "baseline_winner": a["winner"],
            "candidate_winner": b["winner"],
            "baseline_points": a["points"], "candidate_points": b["points"],
            "baseline_turns": a["turns"], "candidate_turns": b["turns"],
            "baseline_remaining_energy": a["remaining_energy"],
            "candidate_remaining_energy": b["remaining_energy"],
            "actor_energy_delta": b["remaining_energy"][actor] - a["remaining_energy"][actor],
            "outcome_changed": a["winner"] != b["winner"],
            "retreat_improved": a["winner"] != actor and b["winner"] == actor,
            "retreat_worsened": a["winner"] == actor and b["winner"] != actor,
            "point_margin_delta": (b["points"][actor] - b["points"][1-actor]) - (a["points"][actor] - a["points"][1-actor]),
            "turn_delta": b["turns"] - a["turns"],
            "actor_baseline_won": a["winner"] == actor,
            "actor_candidate_won": b["winner"] == actor
        })
    if len(records) < target:
        raise AssertionError(f"Only {len(records)} complete pairs; requested {target}")
    improved = sum(x["retreat_improved"] for x in records)
    worsened = sum(x["retreat_worsened"] for x in records)
    unchanged = len(records) - improved - worsened
    by_scenario = {}
    for scenario in sorted({r["scenario"] for r in records}):
        group = [r for r in records if r["scenario"] == scenario]
        by_scenario[scenario] = {"pairs": len(group),
            "improved": sum(r["retreat_improved"] for r in group),
            "worsened": sum(r["retreat_worsened"] for r in group),
            "net_win_changes": sum(r["retreat_improved"] for r in group) - sum(r["retreat_worsened"] for r in group),
            "mean_actor_energy_delta": sum(r["actor_energy_delta"] for r in group) / len(group),
            "mean_point_margin_delta": sum(r["point_margin_delta"] for r in group) / len(group)}
    return {"pairs": len(records), "by_scenario": by_scenario,
            "retreat_improved": improved,
            "retreat_worsened": worsened, "same_winner": unchanged,
            "net_win_changes": improved - worsened,
            "total_actor_energy_delta": sum(r["actor_energy_delta"] for r in records),
            "total_point_margin_delta": sum(r["point_margin_delta"] for r in records),
            "total_turn_delta": sum(r["turn_delta"] for r in records),
            "mean_actor_energy_delta": sum(r["actor_energy_delta"] for r in records) / len(records),
            "mean_point_margin_delta": sum(r["point_margin_delta"] for r in records) / len(records),
            "mean_turn_delta": sum(r["turn_delta"] for r in records) / len(records),
            "records": records,
            "policy_improvement_proven": False,
            "limitations": ["synthetic decks", "forced end of intervention turn",
                            "no real deck holdout", "no production policy change"]}


def main():
    first = measure()
    assert first == measure(), "Paired rollout is not reproducible"
    path = Path("reports/full_policy_paired_rollout.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(first, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"pairs": first["pairs"],
                      "retreat_improved": first["retreat_improved"],
                      "retreat_worsened": first["retreat_worsened"],
                      "same_winner": first["same_winner"],
                      "net_win_changes": first["net_win_changes"],
                      "by_scenario": first["by_scenario"],
                      "report": str(path), "deterministic": True}))


if __name__ == "__main__":
    main()
