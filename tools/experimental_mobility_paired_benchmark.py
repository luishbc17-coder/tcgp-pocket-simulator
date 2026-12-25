"""Opt-in paired evaluation of state-derived mobility decisions.

Synthetic checkpoint fixture, not tournament holdout. Both branches share
the same initial state and RNG; both continue the intervention turn using
RuleAgent. No production RuleAgent changes.
"""
import json
from pathlib import Path
from battle_engine import RuleAgent
from tools.stages45_48_counterfactual_batch import checkpoint
from full_policy_paired_rollout import paired_within_turn_rollout
from experimental_mobility_policy import choose_experimental_mobility, mobility_candidates
from legal_mobility_actions import enumerate_direct_mobility, apply_direct_mobility


def run(target=320, start=134000, scan=10000, cohort='development', include_stay=False):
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
        if decision.action_id == "stay" and not include_stay:
            continue
        actor = battle.current
        player = battle.players[actor]
        opponent = battle.players[1 - actor]
        active = player.active
        replacement = (player.bench[int(decision.action_id.split(':')[1])]
                       if decision.action_id != "stay" else active)
        legal = next(a for a in enumerate_direct_mobility(battle)
                     if a.action_id == decision.action_id)
        features = {
            "active_card": active.card.id,
            "replacement_card": replacement.card.id,
            "selected_stay": decision.action_id == "stay",
            "legal_retreat_count": len(enumerate_direct_mobility(battle)) - 1,
            "active_remaining_hp": active.max_hp - active.damage,
            "replacement_remaining_hp": replacement.max_hp - replacement.damage,
            "opponent_remaining_hp": (
                opponent.active.max_hp - opponent.active.damage if opponent.active else None),
            "active_energy": len(active.energy),
            "replacement_energy": len(replacement.energy),
            "retreat_energy_cost": legal.energy_cost,
            "points_before": [p.points for p in battle.players],
            "turn_at_checkpoint": battle.turn,
            "scores": {c.action_id: {
                "knockout_risk": c.knockout_risk,
                "offensive_readiness": c.offensive_readiness,
                "energy_cost": c.energy_cost}
                for c in mobility_candidates(battle)},
        }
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
        records.append({"cohort": cohort, "features": features, "seed": seed, "scenario": f"{left}_vs_{right}_turn_{turn}",
                        "action": decision.action_id, "actor": actor,
                        "baseline_winner": base, "experimental_winner": experiment,
                        "improved": base != actor and experiment == actor,
                        "worsened": base == actor and experiment != actor,
                        "baseline_points": result["baseline"]["points"],
                        "experimental_points": result["experimental"]["points"],
                        "point_margin_delta": (
                            result["experimental"]["points"][actor]
                            - result["experimental"]["points"][1 - actor]
                            - result["baseline"]["points"][actor]
                            + result["baseline"]["points"][1 - actor]),
                        "energy_delta": (
                            result["experimental"]["remaining_energy"][actor]
                            - result["baseline"]["remaining_energy"][actor]),
                        "turn_delta": (
                            result["experimental"]["turns"]
                            - result["baseline"]["turns"])})
    by_action = {}
    for kind in ("stay", "retreat"):
        subset = [r for r in records if (r["action"] == "stay") == (kind == "stay")]
        by_action[kind] = {
            "pairs": len(subset),
            "improved": sum(r["improved"] for r in subset),
            "worsened": sum(r["worsened"] for r in subset),
            "mean_point_margin_delta": (
                sum(r["point_margin_delta"] for r in subset) / len(subset)
                if subset else None),
        }
    # A no-op stay intervention must exactly reproduce the baseline.
    if any(r["improved"] or r["worsened"] or r["point_margin_delta"]
           or r["energy_delta"] or r["turn_delta"]
           for r in records if r["action"] == "stay"):
        raise AssertionError("Stay/no-op branches diverged under paired replay")
    by_scenario_action = {}
    for scenario in sorted({r["scenario"] for r in records}):
        by_scenario_action[scenario] = {}
        for kind in ("stay", "retreat"):
            subset = [r for r in records if r["scenario"] == scenario
                      and (r["action"] == "stay") == (kind == "stay")]
            by_scenario_action[scenario][kind] = {
                "pairs": len(subset),
                "improved": sum(r["improved"] for r in subset),
                "worsened": sum(r["worsened"] for r in subset),
            }
    by_scenario = {}
    for scenario in sorted({r["scenario"] for r in records}):
        subset = [r for r in records if r["scenario"] == scenario]
        by_scenario[scenario] = {
            "pairs": len(subset), "improved": sum(r["improved"] for r in subset),
            "worsened": sum(r["worsened"] for r in subset)}
    result = {"cohort": cohort, "target": target, "by_action": by_action,
              "stay_decisions": sum(r["action"] == "stay" for r in records),
              "retreat_decisions": sum(r["action"] != "stay" for r in records), "pairs": len(records), "scanned": scanned,
              "changed_decisions": [r for r in records if r["improved"] or r["worsened"]],
              "mean_point_margin_delta": (sum(r["point_margin_delta"] for r in records) / len(records)
                                          if records else None),
              "mean_energy_delta": (sum(r["energy_delta"] for r in records) / len(records)
                                    if records else None),
              "mean_turn_delta": (sum(r["turn_delta"] for r in records) / len(records)
                                  if records else None),
              "improved": sum(r["improved"] for r in records),
              "worsened": sum(r["worsened"] for r in records),
              "by_scenario": by_scenario, "by_scenario_action": by_scenario_action,
              "records": records,
              "policy_improvement_proven": False,
              "limitations": ["synthetic decks",
                              "selection restricted to retreat checkpoints" if not include_stay
                              else "all sampled checkpoints including stay",
                              "full remaining turn uses RuleAgent", "not tournament holdout",
                              "not a full-turn production policy comparison"]}
    path = Path("reports/experimental_mobility_" + cohort + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2) + chr(10), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("records", "changed_decisions")}))
    if len(records) < target:
        raise AssertionError(f"Insufficient decision pairs: {len(records)}/{target}")
    return result


def validate_disjoint_cohorts(cohorts):
    """Fail when development and reserved evaluations reuse a seed."""
    seen = {}
    for cohort in cohorts:
        for record in cohort["records"]:
            seed = record["seed"]
            if seed in seen:
                raise AssertionError(
                    f"Seed {seed} reused in {seen[seed]} and {cohort['cohort']}")
            seen[seed] = cohort["cohort"]
    return len(seen)


if __name__ == "__main__":
    cohorts = [
        run(),
        run(target=160, start=190000, scan=10000, cohort="reserved_seeds"),
        run(target=320, start=240000, scan=10000, cohort="all_decisions", include_stay=True),
        run(target=160, start=310000, scan=10000, cohort="reserved_all_decisions", include_stay=True),
    ]
    print(json.dumps({"distinct_seeds": validate_disjoint_cohorts(cohorts),
                      "cohorts": [c["cohort"] for c in cohorts]}))
