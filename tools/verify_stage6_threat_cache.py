"""Paired stage 6 evaluation against the exact Stage 5 source."""
import importlib.util
import json
from pathlib import Path
from time import perf_counter
from batch_runner import MODE_AGENTS, run_technical_batch
from test_match_diagnostics import deck

path = Path(__file__).with_name("stage5_frozen_projection.py")
spec = importlib.util.spec_from_file_location("stage5_frozen_projection", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
MODE_AGENTS["stage5_frozen_projection"] = module.DecisionPilotFastProjection
common = dict(energy_left=("water",), energy_right=("water",),
              keep_replay=False, collect_details=False, collect_outcomes=True)
rows = []
for index, seed in enumerate((960000, 960101, 960202)):
    modes = ("stage5_frozen_projection", "decision_fast_projection")
    if index % 2:
        modes = modes[::-1]
    observed = {}
    for mode in modes:
        start = perf_counter()
        result = run_technical_batch(deck("a"), deck("b"), games=100,
                                     seed=seed, agent_mode=mode, **common)
        duration = perf_counter() - start
        if result["failed"] or result["completed"] != 100:
            raise RuntimeError(f"Incomplete batch for {mode}")
        observed[mode] = (result["round_outcomes"], duration)
    old, old_time = observed["stage5_frozen_projection"]
    new, new_time = observed["decision_fast_projection"]
    if old != new:
        raise AssertionError(f"Different outcomes at seed {seed}")
    rows.append(dict(seed=seed, games=100, old_seconds=round(old_time,4),
                     new_seconds=round(new_time,4), speedup=round(old_time/new_time,4)))
old_total=sum(r["old_seconds"] for r in rows)
new_total=sum(r["new_seconds"] for r in rows)
speedup=old_total/new_total
print(json.dumps(dict(games=300, outcomes_identical=True, stage6_over_stage5=round(speedup,4),
                      rows=rows),indent=2))
if speedup < .95:
    raise AssertionError(f"Significant slowdown: {speedup:.3f}")
