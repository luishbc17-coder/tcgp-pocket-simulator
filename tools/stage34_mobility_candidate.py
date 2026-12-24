"""Isolated experimental mobility policy; production policy stays untouched."""
from decision_pilot_fast_projection import DecisionPilotFastProjection

class Stage34MobilityCandidate(DecisionPilotFastProjection):
    policy_name="stage34_mobility_candidate"

    @staticmethod
    def _best_route(rows):
        stay=rows[0]
        if stay["finish"]:
            return stay
        # The scoring model already prices attacks, danger and resource costs.
        # Experiment: require a smaller advantage for an available promotion.
        best=max(rows,key=lambda r:r["score"])
        if best["index"] and best["score"]>=stay["score"]+10:
            return best
        return stay

    def _leaf_retreat_when_useful(self,battle):
        # Keep the engine's legal action checks, but trial the less conservative
        # route threshold without modifying the frozen reference.
        return super()._leaf_retreat_when_useful(battle)
