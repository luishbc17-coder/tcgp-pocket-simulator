"""Measure actual stage 11 cache hits without changing the production policy.

The cache candidate is frozen from the rejected PR #35. This is a diagnostic,
not evidence that its identity-based keys are universally safe.
"""
import importlib.util
import json
from collections import Counter
from pathlib import Path
from time import perf_counter
from batch_runner import MODE_AGENTS, run_technical_batch
from test_match_diagnostics import deck

path=Path(__file__).with_name("stage12_frozen_cache_candidate.py")
spec=importlib.util.spec_from_file_location("stage12_frozen_cache_candidate",path)
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class CountedCache(mod.DecisionPilotFastProjection):
    stats=Counter()
    def _forecast(self,*args,**kwargs):
        cls=type(self)
        cls.stats["calls"]+=1
        before=self.pilot_counts["forecast_cache_hits"]
        result=super()._forecast(*args,**kwargs)
        if self.pilot_counts["forecast_cache_hits"]>before:
            cls.stats["hits"]+=1
        return result
    def select_energy_target(self,p):
        type(self).stats["energy_decisions"]+=1
        return super().select_energy_target(p)

MODE_AGENTS["stage12_counted_cache"]=CountedCache
common=dict(energy_left=("water",),energy_right=("water",),keep_replay=False,
            collect_details=False,collect_outcomes=True)
rows=[]
for seed in (102000,102101):
    results={}
    for mode in ("decision_fast_projection","stage12_counted_cache"):
        start=perf_counter()
        result=run_technical_batch(deck("a"),deck("b"),games=100,seed=seed,
                                   agent_mode=mode,**common)
        elapsed=perf_counter()-start
        assert result["completed"]==100 and result["failed"]==0,(mode,result)
        results[mode]=(result["round_outcomes"],elapsed)
    baseline,old=results["decision_fast_projection"]
    candidate,new=results["stage12_counted_cache"]
    assert baseline==candidate,"Cache candidate changed game outcomes"
    rows.append(dict(seed=seed,baseline_seconds=round(old,4),
                     instrumented_cache_seconds=round(new,4),
                     relative_speed=round(old/new,4)))
calls=CountedCache.stats["calls"]
hits=CountedCache.stats["hits"]
print(json.dumps({
    "games":200,"outcomes_identical":True,
    "forecast_calls_with_cache":calls,
    "actual_cache_hits":hits,
    "actual_hit_rate":round(hits/max(1,calls),5),
    "energy_decisions":CountedCache.stats["energy_decisions"],
    "per_seed":rows,
    "note":"Instrumentation adds overhead. Timing is diagnostic only; use uninstrumented A/B for performance decisions."
},indent=2))
