"""Compare generated lists with frozen 10.1 control, in a separate process."""
from itertools import combinations
import json
from pathlib import Path
import subprocess
import sys

import lab11


def summarize(rows, size):
    from benchmark_integrity import paired_summary
    from evolution_statistics import paired_interval
    if not rows or any(len(row['outcomes']) != size for row in rows):
        raise ValueError('Incomplete results')
    wins = [sum(r['outcomes'][i] == 'left' for r in rows) for i in range(size)]
    comparisons = []
    for a, b in combinations(range(size), 2):
        pair = paired_summary([dict(seed=r['seed'], offset=r['offset'],
                                    candidate=r['outcomes'][a], reference=r['outcomes'][b])
                               for r in rows])
        ci = paired_interval(pair['up'], pair['down'], len(rows), size*(size-1)//2)
        comparisons.append(dict(a=a, b=b, **pair, ci_pp=[x*100 for x in ci]))
    best = max(range(size), key=wins.__getitem__)
    clear = all((p['ci_pp'][0] > 0 if best == p['a'] else p['ci_pp'][1] < 0)
                for p in comparisons if best in (p['a'], p['b']))
    return dict(games=len(rows), wins=wins, comparisons=comparisons,
                leader=best if clear and size > 1 else None)


def run(raw, options, rivals, count, seed):
    import reply_search as rs
    from control101 import ControlPilot
    from matchup_compatibility import load_compiled_deck
    from battle_engine import validate_deck
    if not (1 <= len(options) <= 3 and 1 <= len(rivals) <= 5 and
            len(set(rivals)) == len(rivals) and all(0 <= j < 42 for j in rivals)
            and count in lab11.SIZES and 0 <= seed <= 10**10):
        raise ValueError('Invalid panel')
    data, decks = lab11.initialize_worker(raw)
    catalog = json.loads(data['cards.json'])
    indices = []
    for option in options:
        cards = option['cards']
        if sum(cards.values()) != 20 or any(type(n) is not int or not 1 <= n <= 2 for n in cards.values()):
            raise ValueError('Invalid counts')
        compiled = load_compiled_deck(dict(cards=dict(sorted(cards.items()))), catalog)
        zone = tuple(option['energy_types'])
        validate_deck(compiled, zone)
        indices.append(len(rs.common.decks))
        rs.common.decks.append(compiled)
        rs.common.zones.append(zone)
    rows = []
    matchups = []
    for j in rivals:
        games = []
        for r in range(count):
            base = seed + 1000*j
            outcomes = [rs.common.run(i, j, base, r, 1, ControlPilot)[0][0] for i in indices]
            if any(x not in ('left', 'right', 'draw') for x in outcomes):
                raise ValueError('Invalid outcome')
            games.append(dict(rival=j, seed=base, offset=r, outcomes=outcomes))
        rows.extend(games)
        matchups.append(dict(name=decks[j]['name'], **summarize(games, len(options))))
    return dict(policy='10.1', opponent='strategic', options=options, count=count,
                seed=seed, rivals=rivals, overall=summarize(rows, len(options)),
                matchups=matchups, rows=rows)


def isolated(raw, request):
    payload = json.dumps(request).encode() + b'\n' + raw
    proc = subprocess.run([sys.executable, str(Path(__file__).resolve())],
                          input=payload, capture_output=True, timeout=240, check=True)
    return json.loads(proc.stdout)


if __name__ == '__main__':
    request = json.loads(sys.stdin.buffer.readline())
    print(json.dumps(run(sys.stdin.buffer.read(), **request)))
