"""Stage 3: deterministic outcome equivalence across seeds and throughput."""
import json
from time import perf_counter
from batch_runner import run_technical_batch
from test_match_diagnostics import deck

COMMON = dict(energy_left=('water',), energy_right=('water',),
              keep_replay=False, collect_details=False,
              collect_outcomes=True)

def run(policy, games, seed):
    started = perf_counter()
    result = run_technical_batch(deck('a'), deck('b'), games=games,
                                 seed=seed, agent_mode=policy, **COMMON)
    seconds = perf_counter() - started
    if result['failed'] or result['completed'] != games:
        raise RuntimeError(f'{policy}: incomplete batch at seed {seed}')
    return result, seconds

if __name__ == '__main__':
    rows = []
    for index, seed in enumerate((930000, 930101, 930202)):
        order = ('decision_v0921', 'decision_fast_projection')
        if index % 2:
            order = tuple(reversed(order))
        observed = {policy: run(policy, 100, seed) for policy in order}
        baseline, old_seconds = observed['decision_v0921']
        candidate, new_seconds = observed['decision_fast_projection']
        if baseline['round_outcomes'] != candidate['round_outcomes']:
            raise AssertionError(f'Behavior regression at seed {seed}: game outcomes differ')
        rows.append({'seed': seed, 'games': 100, 'outcomes_identical': True,
                     'old_seconds': round(old_seconds, 4),
                     'new_seconds': round(new_seconds, 4),
                     'speedup': round(old_seconds / new_seconds, 4)})
    old_total = sum(row['old_seconds'] for row in rows)
    new_total = sum(row['new_seconds'] for row in rows)
    print(json.dumps({'total_games': 300, 'all_outcomes_identical': True,
                      'aggregate_speedup': round(old_total / new_total, 4),
                      'seeds': rows}, indent=2))
