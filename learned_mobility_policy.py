"""Opt-in learned mobility ranking, separate from production policy.

Retreat must exceed stay by a calibrated positive margin; a neutral or
uncertain learned preference cannot trigger a costly retreat.
"""
from experimental_mobility_policy import mobility_candidates
from experimental_mobility_learning import FEATURES


def choose_learned_mobility(battle, learned, *, retreat_margin=0.0):
    if not 0 <= retreat_margin <= 2:
        raise ValueError("Invalid retreat margin")
    weights = learned["weights"]
    if set(weights) != set(FEATURES) or learned.get("source_cohort") != "development":
        raise ValueError("Invalid or non-development weights")
    candidates = mobility_candidates(battle)
    if not candidates:
        raise ValueError("No legal mobility candidates")
    def score(candidate):
        return sum(float(weights[k]) * float(getattr(candidate, k)) for k in FEATURES)
    legal = [c for c in candidates if c.legal]
    ranked = sorted(legal, key=lambda c: (-score(c), c.action_id))
    stay = next((c for c in legal if c.action_id == "stay"), None)
    best = ranked[0]
    if stay is not None and best.action_id != "stay":
        if score(best) <= score(stay) + retreat_margin:
            return stay
    return best
