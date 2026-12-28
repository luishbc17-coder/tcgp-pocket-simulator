"""Experimental mobility weight fitting from paired decision records.

No production policy changes. The holdout is intentionally not read here.
Training labels compare the chosen intervention to its identical-seed baseline.
"""
from dataclasses import dataclass
import math


FEATURES = ("knockout_risk", "offensive_readiness", "energy_cost")


@dataclass(frozen=True)
class MobilityWeights:
    knockout_risk: float = -1.0
    offensive_readiness: float = 1.0
    energy_cost: float = -0.5
    bias: float = 0.0

    def score(self, values):
        return (self.bias + sum(getattr(self, key) * float(values[key])
                                for key in FEATURES))


def training_examples(records):
    """Use only changed, legal retreat decisions with non-tied win outcomes."""
    examples = []
    for record in records:
        action = record.get("action", "")
        scores = record.get("features", {}).get("scores", {})
        if not action.startswith("retreat:") or action not in scores or "stay" not in scores:
            continue
        improved, worsened = record.get("improved") is True, record.get("worsened") is True
        if improved == worsened:
            continue
        delta = tuple(float(scores[action][k]) - float(scores["stay"][k])
                      for k in FEATURES)
        if not all(math.isfinite(v) for v in delta):
            continue
        examples.append((delta, 1 if improved else -1))
    return examples


def fit_weights(records, *, epochs=100, learning_rate=0.05, l2=0.01):
    """Deterministic regularized logistic preference model; train records only."""
    if epochs < 1 or learning_rate <= 0 or l2 < 0:
        raise ValueError("Invalid optimizer settings")
    examples = training_examples(records)
    if not examples:
        raise ValueError("No informative paired decisions for training")
    weights = [0.0] * len(FEATURES)
    for _ in range(epochs):
        gradient = [l2 * w for w in weights]
        for features, label in examples:
            margin = max(-50.0, min(50.0, label * sum(
                w * v for w, v in zip(weights, features))))
            factor = -label / (1.0 + math.exp(margin))
            for i, value in enumerate(features):
                gradient[i] += factor * value / len(examples)
        weights = [w - learning_rate * g for w, g in zip(weights, gradient)]
    return {"weights": dict(zip(FEATURES, weights)),
            "training_examples": len(examples),
            "training_only": True, "production_promoted": False}
