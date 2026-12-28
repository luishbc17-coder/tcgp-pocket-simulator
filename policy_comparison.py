"""Controlled policy-vs-policy synthetic benchmark with deck-role crossover.

Usage: PYTHONPATH=.:tests python policy_comparison.py --games 1000
Each pair plays twice with policies assigned to opposite decks.
No claims about competitive metagame performance.
"""
import argparse
import itertools
import json
import math
from pathlib import Path
from time import perf_counter

from batch_runner import run_technical_batch
from test_ablation_v09211 import varied
from test_match_diagnostics import deck

POLICIES = ('tactical', 'planning', 'planning_v0915', 'decision_v0921')
SUPPORTED_POLICIES = (*POLICIES, 'decision_before_retreat_fix', 'decision_before_bench_access')


def _wilson_interval(wins, total, z=1.96):
    """Approximate 95% binomial interval; draws excluded."""
    if not total:
        return None
    p = wins / total
    denom = 1 + z*z/total
    center = (p + z*z/(2*total)) / denom
    radius = z*math.sqrt(p*(1-p)/total + z*z/(4*total*total))/denom
    return [max(0., center-radius), min(1., center+radius)]


def _summarize_assignment(assignment):
    a, b = assignment['left_policy'], assignment['right_policy']
    decisive = assignment['wins'][a] + assignment['wins'][b]
    assignment['decisive_win_rate'] = {
        a: assignment['wins'][a]/decisive if decisive else None,
        b: assignment['wins'][b]/decisive if decisive else None,
    }
    return assignment


def run_comparison(games=1000, seed=930000, policies=POLICIES):
    if len(policies) < 2 or len(set(policies)) != len(policies) or any(p not in SUPPORTED_POLICIES for p in policies):
        raise ValueError('policies must be distinct supported modes')
    if type(games) is not int or not 1 <= games <= 100000:
        raise ValueError('games must be 1..100000 per pair and deck assignment')
    if type(seed) is not int or seed < 0:
        raise ValueError('seed must be nonnegative')
    started = perf_counter()
    results = []
    for a, b in itertools.combinations(policies, 2):
        pair = {'policies': [a, b], 'games_per_assignment': games,
                'completed': 0, 'failed': 0, 'wins': {a: 0, b: 0},
                'draws': 0, 'assignments': []}
        for left_policy, right_policy in ((a, b), (b, a)):
            assignment_started = perf_counter()
            wins = {a: 0, b: 0}
            draws = 0
            completed = 0
            observed = 0
            missed = 0
            for offset in range(0, games, 1000):
                count = min(1000, games-offset)
                result = run_technical_batch(
                    varied(), deck('rival'),
                    energy_left=('water',), energy_right=('water',),
                    games=count, seed=seed, round_offset=offset,
                    agent_modes=(left_policy, right_policy),
                    tactical_audit=True, keep_replay=False,
                    collect_details=False, collect_outcomes=False)
                if result['failed'] or result['completed'] != count:
                    raise RuntimeError('Batch failed: '+repr(result.get('errors', [])[:3]))
                outcomes = result['outcomes']
                if (any(type(outcomes.get(key)) is not int or outcomes[key] < 0
                        for key in ('left', 'right', 'draw'))
                        or sum(outcomes[key] for key in ('left', 'right', 'draw')) != count):
                    raise RuntimeError('Invalid outcome accounting: '+repr(outcomes))
                completed += result['completed']
                wins[left_policy] += result['outcomes']['left']
                wins[right_policy] += result['outcomes']['right']
                draws += result['outcomes']['draw']
                audit = result['tactical_audit']
                observed += audit['observed_attack_decisions']
                missed += audit['proven_missed_immediate_wins']
            for policy in (a, b):
                pair['wins'][policy] += wins[policy]
            pair['draws'] += draws
            pair['completed'] += completed
            pair['assignments'].append(_summarize_assignment({
                'left_policy': left_policy, 'right_policy': right_policy,
                'completed': completed, 'wins': wins, 'draws': draws,
                'audited_attacks': observed, 'missed_immediate_wins': missed,
                'elapsed_seconds': round(perf_counter() - assignment_started, 3),
                'games_per_second': round(completed / max(perf_counter() - assignment_started, 1e-9), 3)}))
        pair['decisive_win_rate'] = {
            policy: (pair['wins'][policy] /
                     (pair['wins'][a] + pair['wins'][b])
                     if pair['wins'][a] + pair['wins'][b] else None)
            for policy in (a, b)}
        decisive = pair['wins'][a] + pair['wins'][b]
        pair['win_rate_95pct_interval'] = {policy: _wilson_interval(pair['wins'][policy], decisive) for policy in (a, b)}
        pair['wins_both_deck_assignments'] = {policy: all(row['wins'][policy] > row['wins'][other] for row in pair['assignments'] for other in (a, b) if other != policy) for policy in (a, b)}
        # Explicit decision gate: avoid treating a small positive fluctuation as progress.
        # This is a screening rule, not a substitute for an independent validation set.
        candidate = b
        candidate_rate = pair['decisive_win_rate'][candidate]
        candidate_ci = pair['win_rate_95pct_interval'][candidate]
        pair['candidate_evaluation'] = {
            'baseline': a,
            'candidate': candidate,
            'gain_percentage_points': round(100 * (candidate_rate - 0.5), 3) if candidate_rate is not None else None,
            'threshold_percentage_points': 3.0,
            'passes_screen': bool(
                candidate_rate is not None
                and candidate_rate >= 0.53
                and candidate_ci[0] > 0.5
                and pair['wins_both_deck_assignments'][candidate]
            ),
            'requires_independent_confirmation': True,
        }
        results.append(pair)
    elapsed = max(perf_counter() - started, 1e-9)
    total_games = sum(x['completed'] for x in results)
    return {'kind': 'synthetic_policy_crossover', 'competitive_validity': False,
            'elapsed_seconds': round(elapsed, 3),
            'games_per_second': round(total_games / elapsed, 3),
            'seed': seed, 'games_per_assignment': games,
            'total_games': total_games,
            'pairs': results,
            'caveat': 'Synthetic fixture decks. Policies compete directly; deck assignment is crossed over. These are not competitive metagame win rates.'}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--games', type=int, default=1000)
    parser.add_argument('--seed', type=int, default=930000)
    parser.add_argument('--policies', nargs='+', default=list(POLICIES), choices=SUPPORTED_POLICIES)
    parser.add_argument('--output', type=Path, default=Path('policy-comparison.json'))
    args = parser.parse_args()
    try:
        report = run_comparison(args.games, args.seed, args.policies)
    except ValueError as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({'total_games': report['total_games'],
                      'elapsed_seconds': report['elapsed_seconds'],
                      'games_per_second': report['games_per_second'],
                      'pairs': [{k: p[k] for k in ('policies', 'wins', 'draws',
                                                  'decisive_win_rate', 'win_rate_95pct_interval', 'wins_both_deck_assignments', 'candidate_evaluation')}
                                for p in report['pairs']]}, indent=2))


if __name__ == '__main__':
    main()
