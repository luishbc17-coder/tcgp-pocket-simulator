"""Read-only reserved-cohort diagnostic for learned mobility preferences.

This evaluates decisions already collected under the *old* policy. It does not
estimate a new policy's win rate: that requires fresh full-game rollouts.
"""
import json
from pathlib import Path

from experimental_mobility_learning import FEATURES


def evaluate(weights_data, reserved_data):
    if weights_data.get("source_cohort") != "development":
        raise ValueError("Weights must come from development")
    if reserved_data.get("cohort") not in ("reserved_seeds", "reserved_all_decisions"):
        raise ValueError("Evaluation requires a reserved cohort")
    weights = weights_data["weights"]
    if set(weights) != set(FEATURES):
        raise ValueError("Feature contract mismatch")
    rows = []
    for record in reserved_data["records"]:
        scores = record.get("features", {}).get("scores", {})
        if "stay" not in scores or not record.get("action", "").startswith("retreat:"):
            continue
        action = record["action"]
        if action not in scores:
            continue
        delta = sum(float(weights[k]) * (float(scores[action][k]) -
                    float(scores["stay"][k])) for k in FEATURES)
        label = 1 if record.get("improved") else -1 if record.get("worsened") else 0
        rows.append((delta, label))
    informative = [(delta, label) for delta, label in rows if label]
    return {
        "cohort": reserved_data["cohort"],
        "evaluated_retreat_decisions": len(rows),
        "informative_decisions": len(informative),
        "correct_preference": sum(delta * label > 0
                                  for delta, label in informative),
        "tied_scores": sum(delta == 0 for delta, _ in informative),
        "preference_accuracy": (sum(delta * label > 0 for delta, label in informative)
                                / len(informative) if informative else None),
        "policy_win_rate_measured": False,
        "production_promoted": False,
        "warning": "Retrospective preference diagnostic only; no candidate-policy rollout."
    }


def main():
    root = Path("reports")
    weights = json.loads((root / "experimental_mobility_learned_weights.json").read_text())
    results = []
    for cohort in ("reserved_seeds", "reserved_all_decisions"):
        data = json.loads((root / f"experimental_mobility_{cohort}.json").read_text())
        results.append(evaluate(weights, data))
    output = root / "experimental_mobility_reserved_diagnostic.json"
    output.write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results))


if __name__ == "__main__":
    main()
