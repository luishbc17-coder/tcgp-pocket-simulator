"""Controlled policy-vs-policy synthetic benchmark with deck-role crossover.

Usage: PYTHONPATH=.:tests python policy_comparison.py --games 1000
Each pair plays twice with policies assigned to opposite decks.
No claims about competitive metagame performance.
"""
import argparse
import itertools
import json
from pathlib import Path

from batch_runner import run_technical_batch
from test_ablation_v09211 import varied
from test_match_diagnostics import deck

POLICIES = ('tactical', 'planning', 'planning_v0915', 'decision_v0921')


def run_comparison(games=1000, seed=930000, policies=POLICIES):
    if len(policies) < 2 or len(set(policies)) != len(policies) or any(p not in POLICIES for p in policies):
        raise ValueError('policies must be distinct supported modes')
    if type(games) is not int or not 1 <= games <= 100000:
        raise ValueError('games must be 1..100000 per pair and deck assignment')
    if type(seed) is not int or seed < 0:
        raise ValueError('seed must be nonnegative')
    results = []
    for a, b in itertools.combinations(policies, 2):
        pair = {'policies': [a, b], 'games_per_assignment': games,
                'completed': 0, 'failed': 0, 'wins': {a: 0, b: 0},
                'draws': 0, 'assignments': []}
        for left_policy, right_policy in ((a, b), (b, a)):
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
                    raise RuntimeError('Batch failed: '+repr(result['errors'][:3]))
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
            pair['assignments'].append({
                'left_policy': left_policy, 'right_policy': right_policy,
                'completed': completed, 'wins': wins, 'draws': draws,
                'audited_attacks': observed, 'missed_immediate_wins': missed})
        pair['decisive_win_rate'] = {
            policy: (pair['wins'][policy] /
                     (pair['wins'][a] + pair['wins'][b])
                     if pair['wins'][a] + pair['wins'][b] else None)
            for policy in (a, b)}
        results.append(pair)
    return {'kind': 'synthetic_policy_crossover', 'competitive_validity': False,
            'seed': seed, 'games_per_assignment': games,
            'total_games': sum(x['completed'] for x in results),
            'pairs': results,
            'caveat': 'Synthetic fixture decks. Policies compete directly; deck assignment is crossed over. These are not competitive metagame win rates.'}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--games', type=int, default=1000)
    parser.add_argument('--seed', type=int, default=930000)
    parser.add_argument('--policies', nargs='+', default=list(POLICIES), choices=POLICIES)
    parser.add_argument('--output', type=Path, default=Path('policy-comparison.json'))
    args = parser.parse_args()
    try:
        report = run_comparison(args.games, args.seed, args.policies)
    except ValueError as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({'total_games': report['total_games'],
                      'pairs': [{k: p[k] for k in ('policies', 'wins', 'draws',
                                                  'decisive_win_rate')}
                                for p in report['pairs']]}, indent=2))


if __name__ == '__main__':
    main()
