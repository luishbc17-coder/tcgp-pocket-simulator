"""Audit mobility training signal before interpreting learned weights."""
from collections import Counter


def audit_training_signal(records):
    action_counts = Counter()
    labels = Counter()
    feature_deltas = []
    for row in records:
        action = row.get("action", "")
        action_counts["stay" if action == "stay" else "retreat"] += 1
        if row.get("improved"):
            labels["win_improved"] += 1
        elif row.get("worsened"):
            labels["win_worsened"] += 1
        elif row.get("point_margin_delta", 0) != 0:
            labels["points_changed_only"] += 1
        elif row.get("energy_delta", 0) != 0:
            labels["energy_changed_only"] += 1
        elif row.get("turn_delta", 0) != 0:
            labels["turns_changed_only"] += 1
        else:
            labels["no_observed_difference"] += 1
        scores = row.get("features", {}).get("scores", {})
        if action in scores and "stay" in scores and action != "stay":
            feature_deltas.append(tuple(
                round(scores[action][key] - scores["stay"][key], 8)
                for key in ("knockout_risk", "offensive_readiness", "energy_cost")))
    return {"records": len(records), "actions": dict(action_counts),
            "outcomes": dict(labels),
            "unique_feature_deltas": len(set(feature_deltas)),
            "informative_win_labels": labels["win_improved"] + labels["win_worsened"],
            "diagnostic_only": True}
