"""Train an isolated mobility preference model from development records only.

Reserved cohorts are intentionally never opened by this script. Output is a
diagnostic artifact, not a policy update or evidence of competitive improvement.
"""
import json
from pathlib import Path

from experimental_mobility_learning import fit_weights
from tools.mobility_training_signal_audit import audit_training_signal


def train(source="reports/experimental_mobility_development.json",
          destination="reports/experimental_mobility_learned_weights.json"):
    data = json.loads(Path(source).read_text(encoding="utf-8"))
    if data.get("cohort") != "development":
        raise ValueError("Only the development cohort may be used for fitting")
    signal = audit_training_signal(data["records"])
    result = fit_weights(data["records"])
    result["training_signal_audit"] = signal
    result["source_cohort"] = "development"
    result["holdout_evaluated"] = False
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    print(json.dumps(train(), indent=2))
