"""Opt-in learned mobility ranking, separate from production policy."""
from experimental_mobility_policy import mobility_candidates
from experimental_mobility_learning import FEATURES


def choose_learned_mobility(battle, learned):
    weights = learned["weights"]
    if set(weights) != set(FEATURES) or learned.get("source_cohort") != "development":
        raise ValueError("Invalid or non-development weights")
    candidates = mobility_candidates(battle)
    if not candidates:
        raise ValueError("No legal mobility candidates")
    def score(candidate):
        return sum(float(weights[k]) * float(getattr(candidate, k)) for k in FEATURES)
    return sorted((c for c in candidates if c.legal),
                  key=lambda c: (-score(c), c.action_id))[0]
