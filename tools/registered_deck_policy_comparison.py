"""Paired full-game baseline versus opt-in mobility agent on registered decks.

Same deck, opponent, seed and seating in both arms; held-out seeds remain
separate. Technical engine results only, not certified metagame win rates.
"""
import json
from pathlib import Path
from batch_runner import run_technical_batch
from gameplay_catalog import compile_deck
from battle_engine import RuleAgent
from experimental_mobility_agent import ExperimentalMobilityAgent
from tools.registered_deck_compilation import audit_registered_decks
from tools.registered_deck_cohorts import eligible_decks


def run_policy_comparison(gameplay, limit=3, games=16, diverse=False):
    if type(games) is not int or not 1 <= games <= 1000:
        raise ValueError("games must be 1..1000")
    audit = audit_registered_decks(gameplay, limit, diverse=diverse)
    decks = eligible_decks()
    rows = []
    for matchup in audit["matchups"]:
        row = {"left": matchup["left"], "right": matchup["right"],
               "status": matchup["status"]}
        if row["status"] != "eligible_for_technical_simulation":
            rows.append(row)
            continue
        a = decks[row["left"]]
        b = decks[row["right"]]
        left, err_a = compile_deck(a["cards"], gameplay)
        right, err_b = compile_deck(b["cards"], gameplay)
        if err_a or err_b:
            raise AssertionError("Compilation changed after audit")
        for cohort, seed_key in (("development", "seed_development"),
                                 ("reserved", "seed_reserved")):
            common = dict(energy_left=tuple(a["energy_types"]),
                          energy_right=tuple(b["energy_types"]),
                          left_payload=a, right_payload=b,
                          games=games, seed=matchup[seed_key],
                          keep_replay=False, collect_details=False)
            baseline = run_technical_batch(left, right, **common,
                agent_factories=(RuleAgent, RuleAgent),
                policy_ids=("baseline", "baseline"))
            experimental = run_technical_batch(left, right, **common,
                agent_factories=(ExperimentalMobilityAgent, RuleAgent),
                policy_ids=("experimental_mobility", "baseline"))
            valid = all(x["completed"] == games and x["failed"] == 0
                        for x in (baseline, experimental))
            row[cohort] = {
                "baseline": baseline["outcomes"],
                "experimental": experimental["outcomes"],
                "completed_per_arm": [baseline["completed"], experimental["completed"]],
                "win_rate_delta_left": (
                    (experimental["outcomes"]["left"] - baseline["outcomes"]["left"]) / games
                    if valid else None),
                "valid": valid,
                "mobility_counts": experimental.get("pilot_counts", {}).get("left", {}),
                "mobility_examples": experimental.get("pilot_examples", {}).get("left", []),
            }
        row["status"] = ("completed_policy_comparison"
                         if row["development"]["valid"] and row["reserved"]["valid"]
                         else "incomplete_policy_comparison")
        rows.append(row)
    return {"kind": "registered_deck_full_game_policy_comparison",
            "matchups": rows, "games_per_arm_per_cohort": games,
            "experimental_ai_evaluated": True,
            "competitive_gain_proven": False, "promote_to_default_ai": False,
            "limitations": ["technical partial engine",
                            "policy intervention only at start of turn",
                            "seed-matched aggregate outcomes, not per-game paired discordance",
                            "no promotion without repeatable held-out gains"]}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("gameplay_snapshot")
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--games", type=int, default=16)
    parser.add_argument("--diverse", action="store_true")
    args = parser.parse_args()
    gameplay = json.loads(Path(args.gameplay_snapshot).read_text(encoding="utf-8"))
    result = run_policy_comparison(gameplay, args.limit, args.games, diverse=args.diverse)
    out = Path("reports/registered_deck_policy_comparison.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"completed": sum(m["status"] == "completed_policy_comparison"
                                       for m in result["matchups"]),
                      "planned": len(result["matchups"]),
                      "matchup_deltas": [{
                          "left": m["left"], "right": m["right"],
                          "development": m.get("development", {}).get("win_rate_delta_left"),
                          "reserved": m.get("reserved", {}).get("win_rate_delta_left"),
                          "status": m["status"],
                          "development_mobility": m.get("development", {}).get("mobility_counts"),
                          "reserved_mobility": m.get("reserved", {}).get("mobility_counts")}
                          for m in result["matchups"]],
                      "promote_to_default_ai": False}))
