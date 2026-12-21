"""Run with python benchmark_ko.py cards.json using the same frozen gameplay catalog."""
from collections import Counter
import json
from pathlib import Path
import sys

from batch_runner import run_technical_batch
from c2_training import TRAIN, CHECK
from gameplay_catalog import evolution_line_map
from ko_preview import KnockoutPreview
from matchup_compatibility import load_compiled_deck
from meta_decks import C2_SLUGS, get_preset


def benchmark(cards, games=8, seed=57180000, policy=KnockoutPreview):
    line = evolution_line_map(cards)
    decks = {s: get_preset(s) for s in C2_SLUGS}
    compiled = {s: load_compiled_deck(d, cards) for s, d in decks.items()}
    for i, left in enumerate(TRAIN + CHECK):
        counts = Counter()
        for j, right in enumerate(C2_SLUGS):
            if left == right:
                continue
            def run(candidate):
                report = run_technical_batch(
                    compiled[left], compiled[right], tuple(decks[left]['energy_types']),
                    tuple(decks[right]['energy_types']), line, games=games,
                    seed=seed + (i * len(C2_SLUGS) + j) * games,
                    keep_replay=False, agent_modes=('strategic', 'strategic'),
                    agent_factories=(policy if candidate else None, None),
                    policy_ids=(policy.policy_name if candidate else 'strategic', 'strategic'),
                    collect_details=False, collect_outcomes=True)
                if report['completed'] != games or len(report['round_outcomes']) != games:
                    raise RuntimeError((left, right, report['errors']))
                return report['round_outcomes']
            counts.update(a + '/' + b for a, b in zip(run(False), run(True)))
        yield dict(deck=left, split='check' if left in CHECK else 'train',
                   seed=seed, games_per_rival=games, control_candidate=counts)


if __name__ == '__main__':
    for result in benchmark(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))):
        print(json.dumps(result), flush=True)
