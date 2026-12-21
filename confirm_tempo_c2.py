"""Independent schedule for the frozen ActiveTempo experiment."""
from collections import Counter
import json
from pathlib import Path
import sys

from batch_runner import run_technical_batch
from evolution_statistics import paired_interval
from gameplay_catalog import evolution_line_map
from loss_learning_c2 import ActiveTempo
from matchup_compatibility import load_compiled_deck
from meta_decks import C2_SLUGS, get_preset


def confirm(cards):
    line = evolution_line_map(cards)
    decks = {s: get_preset(s) for s in C2_SLUGS}
    compiled = {s: load_compiled_deck(d, cards) for s, d in decks.items()}
    pairs = Counter()
    for i, a in enumerate(C2_SLUGS):
        for j in range(8):
            b = C2_SLUGS[(i + 1 + 6*j) % len(C2_SLUGS)]
            def run(policy):
                report = run_technical_batch(
                    compiled[a], compiled[b], tuple(decks[a]['energy_types']),
                    tuple(decks[b]['energy_types']), line, games=12,
                    seed=74200000 + 12*(8*i+j), keep_replay=False, collect_details=False,
                    collect_outcomes=True, agent_modes=('strategic', 'strategic'),
                    agent_factories=(policy, None),
                    policy_ids=(policy.policy_name if policy else 'strategic', 'strategic'))
                if report['completed'] != 12 or len(report['round_outcomes']) != 12:
                    raise RuntimeError((a, b, report['errors']))
                return report['round_outcomes']
            pairs.update(x + '/' + y for x, y in zip(run(None), run(ActiveTempo)))
    up = pairs['right/left'] + pairs['draw/left']
    down = pairs['left/right'] + pairs['left/draw']
    n = sum(pairs.values())
    return dict(stage='confirmation', seed=74200000, policy=ActiveTempo.policy_name,
                results=pairs, delta=(up-down)/n, interval95=paired_interval(up, down, n))


if __name__ == '__main__':
    print(json.dumps(confirm(json.loads(Path(sys.argv[1]).read_text(encoding='utf8')))))
