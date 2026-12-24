"""Reproducible CPU profiling for the synthetic simulator workload.

Run with PYTHONPATH=.:tests python tools/profile_batch.py
This measures engine + agent + audit; it does not benchmark metagame accuracy.
"""
import argparse
import cProfile
import io
import json
import pstats
import platform
import time
from pathlib import Path

from batch_runner import run_technical_batch
from test_match_diagnostics import deck


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--games', type=int, default=200)
    parser.add_argument('--seed', type=int, default=930000)
    parser.add_argument('--agent', default='decision_v0921')
    parser.add_argument('--output', type=Path, default=Path('profiling-report.json'))
    args = parser.parse_args()
    if not 1 <= args.games <= 1000:
        parser.error('games must be 1..1000')
    kwargs = dict(energy_left=('water',), energy_right=('water',),
                  games=args.games, seed=args.seed, agent_mode=args.agent,
                  keep_replay=False, collect_details=False,
                  collect_outcomes=False)
    # Untimed warmup avoids import/startup overhead dominating short samples.
    run_technical_batch(deck('a'), deck('b'), **{**kwargs, 'games': 4})
    profiler = cProfile.Profile()
    started = time.perf_counter()
    profiler.enable()
    result = run_technical_batch(deck('a'), deck('b'), **kwargs)
    profiler.disable()
    elapsed = time.perf_counter() - started
    if result['completed'] != args.games or result['failed']:
        raise RuntimeError('Profiling workload did not complete: ' +
                           repr({'completed': result['completed'],
                                 'failed': result['failed']}))
    stats = pstats.Stats(profiler)
    rows = []
    for (filename, line, function), (primitive_calls, total_calls, own, cumulative, _) in stats.stats.items():
        rows.append(dict(file=Path(filename).name, line=line, function=function,
                         calls=total_calls, own_seconds=round(own, 6),
                         cumulative_seconds=round(cumulative, 6)))
    rows.sort(key=lambda row: (-row['own_seconds'], -row['cumulative_seconds']))
    report = dict(kind='synthetic_cpu_profile', agent=args.agent, games=args.games,
                  seed=args.seed, python=platform.python_version(),
                  elapsed_seconds=round(elapsed, 4),
                  games_per_second=round(args.games / elapsed, 4),
                  top_self_time=rows[:30],
                  note='cProfile adds overhead; compare within the same profiling environment, not directly to unprofiled throughput.')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
