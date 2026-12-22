"""Reproducible tactical-audit pilot on synthetic fixture decks.

Run with: PYTHONPATH=.:tests python tactical_benchmark.py --games 1000 --output tactical.json
These fixture decks are NOT a verified competitive metagame.
"""
import argparse
import json
from pathlib import Path
from batch_runner import run_technical_batch
from test_ablation_v09211 import varied
from test_match_diagnostics import deck


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--games', type=int, default=1000)
    parser.add_argument('--seed', type=int, default=920000)
    parser.add_argument('--offset', type=int, default=0)
    parser.add_argument('--mode', choices=('baseline','tactical','strategic'), default='strategic')
    parser.add_argument('--output', type=Path, default=Path('tactical-benchmark.json'))
    args = parser.parse_args()
    if not 1 <= args.games <= 100000 or args.offset < 0:
        parser.error('games must be 1..100000 and offset nonnegative')
    totals = dict(completed=0, failed=0, observed=0, missed=0)
    outcomes = dict(left=0, right=0, draw=0)
    attacks = {}
    examples = []
    for local_offset in range(0, args.games, 1000):
        count = min(1000, args.games-local_offset)
        result = run_technical_batch(
            varied(), deck('rival'), energy_left=('water',),
            energy_right=('water',), games=count, seed=args.seed,
            round_offset=args.offset+local_offset, agent_mode=args.mode,
            tactical_audit=True, keep_replay=False,
            collect_details=False, collect_outcomes=False,
        )
        totals['completed'] += result['completed']
        totals['failed'] += result['failed']
        for key in outcomes:
            outcomes[key] += result['outcomes'][key]
        audit = result['tactical_audit']
        totals['observed'] += audit['observed_attack_decisions']
        totals['missed'] += audit['proven_missed_immediate_wins']
        for attack, n in audit['by_chosen_attack'].items():
            attacks[attack] = attacks.get(attack, 0) + n
        examples.extend(audit['examples'][:max(0, 20-len(examples))])
        if result['failed']:
            raise RuntimeError('Invalid batch; no success report will be published: '+repr(result['errors'][:3]))
    report = {
        'kind': 'synthetic_fixture_tactical_audit',
        'competitive_validity': False,
        'policy_changed': False,
        'mode': args.mode,
        'seed': args.seed,
        'round_offset': args.offset,
        'requested_games': args.games,
        **totals,
        'outcomes': outcomes,
        'missed_wins_per_1000_attacks': (
            1000*totals['missed']/totals['observed'] if totals['observed'] else None),
        'by_attack': dict(sorted(attacks.items())),
        'examples': examples,
        'caveat': 'Synthetic test decks; audit observes deterministic immediate wins only.',
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k:report[k] for k in ('requested_games','completed','failed','observed','missed','missed_wins_per_1000_attacks')}, indent=2))


if __name__ == '__main__':
    main()
