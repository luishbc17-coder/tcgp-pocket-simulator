"""Stage 3: strict outcome equivalence and comparable unprofiled throughput."""
import json
from time import perf_counter
from batch_runner import run_technical_batch
from test_match_diagnostics import deck

COMMON = dict(energy_left=('water',), energy_right=('water',),
              seed=930000, keep_replay=False, collect_details=False,
              collect_outcomes=True)

def run(policy, games):
    started = perf_counter()
    result = run_technical_batch(deck('a'), deck('b'), games=games,
                                 agent_mode=policy, **COMMON)
    seconds = perf_counter() - started
    if result['failed'] or result['completed'] != games:
        raise RuntimeError(f'{policy}: incomplete batch')
    return result, seconds

if __name__ == '__main__':
    baseline, old_seconds = run('decision_v0921', 40)
    candidate, new_seconds = run('decision_fast_projection', 40)
    if baseline['round_outcomes'] != candidate['round_outcomes']:
        raise AssertionError('Behavior regression: game outcomes differ')
    print(json.dumps({'games': 40, 'seed': COMMON['seed'],
                      'outcomes_identical': True,
                      'old_seconds': round(old_seconds, 4),
                      'new_seconds': round(new_seconds, 4),
                      'speedup': round(old_seconds/new_seconds, 4)}, indent=2))
