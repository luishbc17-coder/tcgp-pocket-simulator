"""Stage 4 isolated paired performance comparison against the Stage 3 merged code."""
import importlib.util
import json
from pathlib import Path
from time import perf_counter

from batch_runner import MODE_AGENTS, run_technical_batch
from test_match_diagnostics import deck

baseline_path = Path(__file__).with_name("stage3_frozen_projection.py")
spec = importlib.util.spec_from_file_location("stage3_projection_baseline", baseline_path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
MODE_AGENTS["stage3_projection_baseline"] = module.DecisionPilotFastProjection

COMMON = dict(energy_left=("water",), energy_right=("water",),
              keep_replay=False, collect_details=False, collect_outcomes=True)

def run(policy, seed, games=100):
    start = perf_counter()
    result = run_technical_batch(deck("a"), deck("b"), games=games, seed=seed,
                                 agent_mode=policy, **COMMON)
    elapsed = perf_counter() - start
    if result["failed"] or result["completed"] != games:
        raise RuntimeError(f"Incomplete run: {policy}, seed={seed}")
    return result["round_outcomes"], elapsed

rows = []
for i, seed in enumerate((940000, 940101, 940202)):
    policies = ("stage3_projection_baseline", "decision_fast_projection")
    if i % 2:
        policies = tuple(reversed(policies))
    results = {policy: run(policy, seed) for policy in policies}
    before, t_before = results["stage3_projection_baseline"]
    after, t_after = results["decision_fast_projection"]
    if before != after:
        raise AssertionError(f"Stage 4 changes outcomes at seed {seed}")
    rows.append(dict(seed=seed, games=100, stage3_seconds=round(t_before, 4),
                     stage4_seconds=round(t_after, 4), speedup=round(t_before/t_after, 4)))
total_before = sum(row["stage3_seconds"] for row in rows)
total_after = sum(row["stage4_seconds"] for row in rows)
speedup = total_before / total_after
print(json.dumps(dict(games=300, identical=True, stage4_over_stage3=round(speedup, 4),
                      rows=rows), indent=2))
# Allow noise up to 5%; do not promote a material slowdown.
if speedup < .95:
    raise AssertionError(f"Stage 4 regression: speedup {speedup:.3f}")
