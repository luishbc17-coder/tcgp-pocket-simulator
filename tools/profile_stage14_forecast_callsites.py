"""Profile forecast work by call site and time, without changing the production AI."""
from collections import Counter,defaultdict
from contextlib import contextmanager
from time import perf_counter
import json
from batch_runner import MODE_AGENTS,run_technical_batch
from decision_pilot_fast_projection import DecisionPilotFastProjection
from test_match_diagnostics import deck

class CallsitePilot(DecisionPilotFastProjection):
    counts=Counter()
    timings=defaultdict(float)
    @contextmanager
    def _scope(self,name):
        previous=getattr(self,"_profile_scope","other")
        self._profile_scope=name
        try:
            yield
        finally:
            self._profile_scope=previous
    def _forecast(self,*args,**kwargs):
        scope=getattr(self,"_profile_scope","other")
        start=perf_counter()
        try:
            return super()._forecast(*args,**kwargs)
        finally:
            cls=type(self)
            cls.counts["forecast_"+scope]+=1
            cls.timings["forecast_"+scope]+=perf_counter()-start
    def _threat(self,*args,**kwargs):
        with self._scope("threat"):
            return super()._threat(*args,**kwargs)
    def _next_value(self,*args,**kwargs):
        with self._scope("next_value"):
            return super()._next_value(*args,**kwargs)
    def _evaluate(self,*args,**kwargs):
        type(self).counts["evaluate"]+=1
        with self._scope("direct_evaluate"):
            return super()._evaluate(*args,**kwargs)
    def _routes(self,*args,**kwargs):
        type(self).counts["routes"]+=1
        return super()._routes(*args,**kwargs)
    def select_energy_target(self,*args,**kwargs):
        type(self).counts["energy_decisions"]+=1
        return super().select_energy_target(*args,**kwargs)

MODE_AGENTS["stage14_profiled"]=CallsitePilot
common=dict(energy_left=("water",),energy_right=("water",),keep_replay=False,
            collect_details=False,collect_outcomes=True)
baseline=run_technical_batch(deck("a"),deck("b"),games=100,seed=104000,
                             agent_mode="decision_fast_projection",**common)
candidate=run_technical_batch(deck("a"),deck("b"),games=100,seed=104000,
                              agent_mode="stage14_profiled",**common)
assert baseline["completed"]==candidate["completed"]==100
assert baseline["failed"]==candidate["failed"]==0
assert baseline["round_outcomes"]==candidate["round_outcomes"],"Profiling changed outcomes"
counts=CallsitePilot.counts
total=sum(v for k,v in counts.items() if k.startswith("forecast_"))
print(json.dumps({
    "games":100,"outcomes_identical":True,
    "forecast_calls":total,
    "calls_by_origin":{k.removeprefix("forecast_"):v for k,v in counts.items() if k.startswith("forecast_")},
    "call_share_by_origin":{k.removeprefix("forecast_"):round(v/max(1,total),4) for k,v in counts.items() if k.startswith("forecast_")},
    "forecast_seconds_by_origin":{k.removeprefix("forecast_"):round(v,4) for k,v in CallsitePilot.timings.items()},
    "other_counts":{k:v for k,v in counts.items() if not k.startswith("forecast_")},
    "note":"Per-call perf_counter instrumentation adds overhead; timings rank call sites, not speedups."
},indent=2,sort_keys=True))
