"""Stage 35 isolated experiment: prioritize survival when evaluating retreat routes."""
from decision_pilot_fast_projection import DecisionPilotFastProjection

class Stage35RiskCandidate(DecisionPilotFastProjection):
    policy_name = "stage35_risk_candidate"

    def _evaluate(self, b, p, foe, active, bench, *, cost=0, items=0,
                  supporter=False, promoted=False, evolutions=None):
        row = super()._evaluate(
            b, p, foe, active, bench, cost=cost, items=items,
            supporter=supporter, promoted=promoted, evolutions=evolutions
        )
        if row["finish"]:
            return row
        # Reward survival margin; punish immediate lethal response more when
        # the rival is close to winning. No hidden-information lookahead.
        remaining = row["hp"] - row["threat"]
        if row["danger"]:
            row["score"] -= 18 + (18 if foe.points >= 2 else 0)
        elif remaining > 0:
            row["score"] += min(18, remaining * .12)
        return row
