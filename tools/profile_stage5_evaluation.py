"""Stage 5: reproducible CPU profiling of the experimental projection policy.

Profiles the same fixed-seed batch, then prints the expensive functions by
cumulative time. Does not modify agent behavior or the default policy.
"""
import cProfile
import io
import json
import pstats
from time import perf_counter

from batch_runner import run_technical_batch
from test_match_diagnostics import deck

GAMES = 100
SEED = 950001
POLICY = "decision_fast_projection"
KWARGS = dict(energy_left=("water",), energy_right=("water",),
              keep_replay=False, collect_details=False, collect_outcomes=True)

profile = cProfile.Profile()
start = perf_counter()
profile.enable()
result = run_technical_batch(deck("a"), deck("b"), games=GAMES, seed=SEED,
                             agent_mode=POLICY, **KWARGS)
profile.disable()
elapsed = perf_counter() - start
if result["failed"] or result["completed"] != GAMES:
    raise RuntimeError("Profiling batch did not finish successfully")

stats = pstats.Stats(profile).strip_dirs().sort_stats("cumulative")
buffer = io.StringIO()
stats.stream = buffer
stats.print_stats(35)
print(json.dumps({"policy": POLICY, "seed": SEED, "games": GAMES,
                  "elapsed_seconds": round(elapsed, 4),
                  "completed": result["completed"], "failed": result["failed"]},
                 indent=2))
print("TOP 35 CPU HOTSPOTS (cumulative time)")
print(buffer.getvalue())

# Explicitly report the tactical evaluation functions even when outside top 35.
for name in ("_routes", "_evaluate", "_forecast", "_threat",
             "_next_value", "predicted_damage", "available_attacks",
             "can_pay_energy", "retreat_cost"):
    matches = [(fn, values) for fn, values in stats.stats.items() if fn[2] == name]
    for fn, values in sorted(matches, key=lambda item: item[1][3], reverse=True):
        cc, nc, tt, ct, callers = values
        print(f"HOTSPOT {name} {fn[0]}:{fn[1]} calls={nc} self={tt:.4f}s cumulative={ct:.4f}s")
