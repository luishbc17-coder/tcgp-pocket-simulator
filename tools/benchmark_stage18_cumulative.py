"""Compare shallow projection copies with frozen mainline over paired games."""
import importlib.util
import json
from pathlib import Path
from time import perf_counter
from batch_runner import MODE_AGENTS, run_technical_batch
from test_match_diagnostics import deck

spec=importlib.util.spec_from_file_location("stage7_baseline_projection",Path(__file__).with_name("stage7_baseline_projection.py"))
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
MODE_AGENTS["stage7_baseline_projection"]=module.DecisionPilotFastProjection
common=dict(energy_left=("water",),energy_right=("water",),keep_replay=False,
            collect_details=False,collect_outcomes=True)
rows=[]
for i,seed in enumerate((108000,108101,108202)):
    modes=("stage7_baseline_projection","decision_fast_projection")
    if i%2: modes=modes[::-1]
    observed={}
    for mode in modes:
        t=perf_counter()
        result=run_technical_batch(deck("a"),deck("b"),games=300,seed=seed,
                                   agent_mode=mode,**common)
        elapsed=perf_counter()-t
        if result["failed"] or result["completed"]!=300:
            raise RuntimeError(f"Incomplete: {mode} seed {seed}")
        observed[mode]=(result["round_outcomes"],elapsed)
    before,t0=observed["stage7_baseline_projection"]
    after,t1=observed["decision_fast_projection"]
    if before!=after: raise AssertionError(f"Behavior changed for seed {seed}")
    rows.append(dict(seed=seed,games=300,baseline_seconds=round(t0,4),
                     candidate_seconds=round(t1,4),speedup=round(t0/t1,4)))
old=sum(r["baseline_seconds"] for r in rows)
new=sum(r["candidate_seconds"] for r in rows)
speedup=old/new
print(json.dumps(dict(games=900,reference='frozen stage7 projection, not original project baseline',outcomes_identical=True,aggregate_speedup=round(speedup,4),
                      rows=rows),indent=2))
if speedup<.95: raise AssertionError(f"Candidate slowed down by more than 5%: {speedup:.4f}")
