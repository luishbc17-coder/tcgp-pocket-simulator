"""Opt-in paired evaluation of state-derived mobility decisions.

Synthetic checkpoint fixture, not tournament holdout. Both branches share
the same initial state and RNG; the existing harness ends the decision turn
after the intervention. No production RuleAgent changes.
"""
import json
from pathlib import Path
from battle_engine import RuleAgent
from tools.stages45_48_counterfactual_batch import checkpoint
from full_policy_paired_rollout import paired_within_turn_rollout
from experimental_mobility_policy import choose_experimental_mobility
from legal_mobility_actions import enumerate_direct_mobility, apply_direct_mobility


def run(target=320, start=134000, scan=10000):
    records = []
    scanned = 0
    for seed in range(start, start + scan):
        if len(records) >= target:
            break
        scanned += 1
        scenario = (("mobility", "pressure", 4),
                    ("pressure", "mobility", 6),
                    ("mobility", "mobility", 8))[seed % 3]
        left, right, turn = scenario
        found = checkpoint(seed, turn, left, right)
        if found is None:
            continue
        battle, _ = found
        decision = choose_experimental_mobility(battle)
        if decision.action_id == "stay":
            continue
        actor = battle.current
        def intervention(candidate):
            action = next(a for a in enumerate_direct_mobility(candidate)
                          if a.action_id == decision.action_id)
            apply_direct_mobility(candidate, action)
        result = paired_within_turn_rollout(
            battle, intervention,
            lambda active: RuleAgent().play_turn(active, already_started=True),
            RuleAgent)
        if not result["complete"]:
            continue
        base = result["baseline"]["winner"]
        experiment = result["experimental"]["winner"]
        records.append({"seed": seed, "scenario": f"{left}_vs_{right}_turn_{turn}",
                        "action": decision.action_id, "actor": actor,
                        "baseline_winner": base, "experimental_winner": experiment,
                        "improved": base != actor and experiment == actor,
                        "worsened": base == actor and experiment != actor})
    by_scenario = {}
    for scenario in sorted({r["scenario"] for r in records}):
        subset = [r for r in records if r["scenario"] == scenario]
        by_scenario[scenario] = {
            "pairs": len(subset), "improved": sum(r["improved"] for r in subset),
            "worsened": sum(r["worsened"] for r in subset)}
    result = {"target": target, "pairs": len(records), "scanned": scanned,
              "improved": sum(r["improved"] for r in records),
              "worsened": sum(r["worsened"] for r in records),
              "by_scenario": by_scenario, "records": records,
              "policy_improvement_proven": False,
              "limitations": ["synthetic decks", "only checkpoints where policy chooses retreat",
                              "full remaining turn uses RuleAgent", "not tournament holdout",
                              "not a full-turn production policy comparison"]}
    path = Path("reports/experimental_mobility_paired.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2) + chr(10), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "records"}))
    if len(records) < target:
        raise AssertionError(f"Insufficient retreat-decision pairs: {len(records)}/{target}")
    return result


if __name__ == "__main__":
    run()
