"""Fail-closed comparison of development and held-out technical matchup outcomes.

This checks stability of the same baseline agent across disjoint seeds;
it does not claim experimental AI improvement or competitive win rates.
"""
import json
from pathlib import Path


def compare_registered_matchups(report, max_winrate_drift=0.15):
    if not 0 <= max_winrate_drift <= 1:
        raise ValueError("max_winrate_drift must be between 0 and 1")
    rows = []
    for matchup in report["matchups"]:
        row = {"left": matchup["left"], "right": matchup["right"],
               "status": matchup["status"]}
        if matchup["status"] != "completed_technical_comparison":
            row["regression_status"] = "not_evaluable"
            rows.append(row)
            continue
        cohorts = []
        for label in ("development", "reserved"):
            batch = matchup[label]
            completed = batch["completed"]
            failed = batch["failed"]
            configured = batch["configured"]
            outcomes = batch["outcomes"]
            if completed != configured or failed or sum(outcomes.values()) != completed:
                raise ValueError(f"Incomplete or inconsistent {label} for {row['left']}")
            cohorts.append({"cohort": label, "completed": completed,
                            "left_win_rate": outcomes["left"] / completed,
                            "right_win_rate": outcomes["right"] / completed,
                            "draw_rate": outcomes["draw"] / completed})
        drift = abs(cohorts[0]["left_win_rate"] - cohorts[1]["left_win_rate"])
        row.update({"cohorts": cohorts, "left_winrate_drift": drift,
                    "regression_status": ("stable_across_seeds" if drift <= max_winrate_drift
                                          else "seed_sensitive")})
        rows.append(row)
    return {"kind": "registered_deck_baseline_seed_stability",
            "matchups": rows,
            "evaluated": sum(r["regression_status"] != "not_evaluable" for r in rows),
            "seed_sensitive": sum(r["regression_status"] == "seed_sensitive" for r in rows),
            "experimental_ai_evaluated": False, "competitive_gain_proven": False,
            "limitations": ["same baseline policy in both cohorts",
                            "seed stability is not an experimental policy comparison",
                            "small cohorts can have large random fluctuations"]}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("matchup_report")
    args = parser.parse_args()
    report = json.loads(Path(args.matchup_report).read_text(encoding="utf-8"))
    result = compare_registered_matchups(report)
    out = Path("reports/registered_deck_seed_stability.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"evaluated": result["evaluated"],
                      "seed_sensitive": result["seed_sensitive"]}))
