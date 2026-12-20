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


def matchup_plan(rows, rivals, size):
    """Fit on early offsets, evaluate once on disjoint later offsets."""
    from benchmark_integrity import paired_summary
    from evolution_statistics import paired_interval
    if size < 2 or len(rivals) < 2:
        return None
    groups = [[r for r in rows if r['rival'] == j] for j in rivals]
    half = len(groups[0]) // 2
    if not half or any(sorted(r['offset'] for r in g) != list(range(2*half)) for g in groups):
        raise ValueError('Incomplete split')
    if len({r['seed']+r['offset'] for r in rows}) != len(rows):
        raise ValueError('Overlapping seeds')

    def wins(sample):
        return [sum(r['outcomes'][i] == 'left' for r in sample) for i in range(size)]

    train = wins([r for r in rows if r['offset'] < half])
    base = train.index(max(train))
    detail, pairs = [], []
    for j, group in zip(rivals, groups):
        local = wins([r for r in group if r['offset'] < half])
        pick = base if local[base] == max(local) else local.index(max(local))
        held = [r for r in group if r['offset'] >= half]
        scores = wins(held)
        detail.append(dict(rival=j, pick=pick, training=local, fixed=scores[base], selected=scores[pick]))
        pairs.extend(dict(seed=r['seed'], offset=r['offset'], reference=r['outcomes'][base],
                          candidate=r['outcomes'][pick]) for r in held)
    stats = paired_summary(pairs)
    bounds = paired_interval(stats['up'], stats['down'], len(pairs))
    return dict(base=base, half=half, details=detail, stats=stats, ci_pp=[100*x for x in bounds])


def run(raw, options, rivals, count, seed):
    import reply_search as rs
    from control101 import ControlPilot
    from matchup_compatibility import load_compiled_deck
    from battle_engine import validate_deck
    if not (1 <= len(options) <= 3 and 1 <= len(rivals) <= 5 and
            len(set(rivals)) == len(rivals) and all(0 <= j < 42 for j in rivals)
            and count in lab11.SIZES and 0 <= seed <= 10**10):
        raise ValueError('Invalid panel')
    backup, model = lab11.unpack(raw)
    data, decks = lab11.initialize_worker(backup)
    pilot = lab11.pilot102(model) if model is not None else ControlPilot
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
            outcomes = [rs.common.run(i, j, base, r, 1, pilot)[0][0] for i in indices]
            if any(x not in ('left', 'right', 'draw') for x in outcomes):
                raise ValueError('Invalid outcome')
            games.append(dict(rival=j, seed=base, offset=r, outcomes=outcomes))
        rows.extend(games)
        matchups.append(dict(name=decks[j]['name'], **summarize(games, len(options))))
    return dict(plan=matchup_plan(rows, rivals, len(options)), policy='v0.10.2' if model is not None else '10.1', opponent='strategic', options=options, count=count,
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
