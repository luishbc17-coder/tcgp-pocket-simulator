"""Diagnostic only: count projection work within energy attachment decisions.

No production policy modifications. Fingerprints are observational approximations,
NOT safe memoization keys: omitted game state may affect forecasts.
"""
from collections import Counter
import json
from batch_runner import MODE_AGENTS, run_technical_batch
from decision_pilot_fast_projection import DecisionPilotFastProjection
from test_match_diagnostics import deck

class MeasuredPilot(DecisionPilotFastProjection):
    policy_name="decision_measured_projection"
    counts=Counter()
    per_decision=[]
    def _forecast(self,b,attacker,defender,bench,*,promoted=False,future=False,owner=None):
        cls=type(self)
        cls.counts["forecast_total"]+=1
        if getattr(self,"_measuring_energy",False):
            cls.counts["forecast_in_energy"]+=1
            signature=(
                attacker.card.name,attacker.damage,tuple(attacker.energy),attacker.status,
                attacker.entered_active_at,attacker.mirror_shot_pending,
                defender.card.name,defender.damage,defender.status,defender.disguise_ready,
                tuple((x.card.name,x.damage,tuple(x.energy),x.status) for x in bench),
                promoted,future,owner.active_damage_supporter if owner else None,
                b.stadium.name if getattr(b.stadium,"name",None) else str(b.stadium),
                b.turn,
            )
            if signature in self._energy_signatures:
                cls.counts["repeat_approx_forecast_in_energy"]+=1
            self._energy_signatures.add(signature)
        return super()._forecast(b,attacker,defender,bench,promoted=promoted,future=future,owner=owner)
    def _evaluate(self,*args,**kwargs):
        type(self).counts["evaluate_total"]+=1
        if getattr(self,"_measuring_energy",False):
            type(self).counts["evaluate_in_energy"]+=1
        return super()._evaluate(*args,**kwargs)
    def _routes(self,*args,**kwargs):
        type(self).counts["routes_total"]+=1
        if getattr(self,"_measuring_energy",False):
            type(self).counts["routes_in_energy"]+=1
        return super()._routes(*args,**kwargs)
    def select_energy_target(self,p):
        cls=type(self)
        if not getattr(self,"_context_battle",None) or not p.active or not p.selected_energy:
            return super().select_energy_target(p)
        before=dict(cls.counts)
        self._energy_signatures=set()
        self._measuring_energy=True
        try:
            return super().select_energy_target(p)
        finally:
            self._measuring_energy=False
            cls.counts["energy_decisions"]+=1
            cls.per_decision.append({
                "board_size":len(p.all_in_play()),
                "forecasts":cls.counts["forecast_in_energy"]-before.get("forecast_in_energy",0),
                "evaluations":cls.counts["evaluate_in_energy"]-before.get("evaluate_in_energy",0),
                "routes":cls.counts["routes_in_energy"]-before.get("routes_in_energy",0),
                "approx_repeats":cls.counts["repeat_approx_forecast_in_energy"]-before.get("repeat_approx_forecast_in_energy",0),
            })

MODE_AGENTS["decision_measured_projection"]=MeasuredPilot
seed=100100
common=dict(energy_left=("water",),energy_right=("water",),keep_replay=False,
            collect_details=False,collect_outcomes=True)
baseline=run_technical_batch(deck("a"),deck("b"),games=100,seed=seed,
                             agent_mode="decision_fast_projection",**common)
measured=run_technical_batch(deck("a"),deck("b"),games=100,seed=seed,
                             agent_mode="decision_measured_projection",**common)
assert baseline["completed"]==measured["completed"]==100
assert baseline["failed"]==measured["failed"]==0
assert baseline["round_outcomes"]==measured["round_outcomes"],"Instrumentation changed outcomes"
rows=MeasuredPilot.per_decision
counts=MeasuredPilot.counts
summary={
    "games":100,"outcomes_identical":True,
    "counts":dict(counts),
    "energy_forecast_share":round(counts["forecast_in_energy"]/max(1,counts["forecast_total"]),4),
    "approx_repeat_share_within_energy":round(counts["repeat_approx_forecast_in_energy"]/max(1,counts["forecast_in_energy"]),4),
    "per_energy_decision":{
        "count":len(rows),
        "mean_forecasts":round(sum(x["forecasts"] for x in rows)/max(1,len(rows)),2),
        "max_forecasts":max((x["forecasts"] for x in rows),default=0),
        "mean_evaluations":round(sum(x["evaluations"] for x in rows)/max(1,len(rows)),2),
    },
    "by_board_size":{
        str(n):{"decisions":sum(x["board_size"]==n for x in rows),
                "forecasts":sum(x["forecasts"] for x in rows if x["board_size"]==n),
                "approx_repeats":sum(x["approx_repeats"] for x in rows if x["board_size"]==n)}
        for n in sorted(set(x["board_size"] for x in rows))
    },
    "warning":"Approximate repeated signatures are diagnostic only, not proven safe cache keys."
}
print(json.dumps(summary,indent=2,sort_keys=True))
