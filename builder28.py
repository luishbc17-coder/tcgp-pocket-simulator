"""Two bounded rounds of matchup-directed trainer substitutions."""
from collections import Counter
from itertools import combinations
import builder12


def signature(cards):
    return tuple(sorted(cards.items()))


def candidates(base, pool, fixed, catalog, seen, size):
    cards = Counter(base['cards'])
    if sum(cards.values()) != 20 or not cards >= Counter(fixed):
        raise ValueError('Invalid starting list')
    def trainers(diff):
        return [i for i in sorted(diff.elements()) if catalog[i]['type'] == 'Trainer']
    seen = set(seen)
    proposals = []
    for donor in pool:
        if donor['energy_types'] != base['energy_types']:
            continue
        other = Counter(donor['cards'])
        cuts = trainers((cards-other) & (cards-Counter(fixed)))
        adds = trainers(other-cards)
        for cut in combinations(cuts, size):
            for add in combinations(adds, size):
                new = cards - Counter(cut) + Counter(add)
                key = signature(new)
                if key in seen or sum(new.values()) != 20 or not new >= Counter(fixed):
                    continue
                names = Counter(catalog[i]['name'] for i in new.elements())
                if max(names.values()) > 2:
                    continue
                def label(ids):
                    return ' + '.join(catalog[i]['name'] for i in ids)
                proposals.append(dict(name=label(cut)+' → '+label(add),
                                      cards=dict(new), energy_types=base['energy_types']))
                seen.add(key)
                if len(proposals) == 2:
                    return proposals
    return proposals


def optimize(raw, result, fixed, catalog, progress=None):
    options = result['options']
    wins = result['overall']['wins']
    first = wins.index(max(wins))
    original = base = options[first]
    seen = {signature(o['cards']) for o in options}
    rivals = result['rivals']
    seed = result['seed']
    direction = 1 if seed <= 10**10-4000000 else -1
    history = []
    def evaluate(lists, stage, count):
        if progress:
            progress(stage)
        return builder12.isolated(raw, dict(options=lists, rivals=rivals,
            count=count, seed=seed+direction*(stage+1)*1000000))
    panel, idx = result, first
    for stage in (1, 2):
        weak = min(range(len(rivals)), key=lambda j: panel['matchups'][j]['wins'][idx])
        performance = result['matchups'][weak]['wins']
        pool = [options[i] for i in sorted(range(len(options)), key=lambda i: -performance[i])]
        one = candidates(base, pool, fixed, catalog, seen, 1)
        two = candidates(base, pool, fixed, catalog, seen, 2)
        trials = ([one[0], two[0]] if one and two else one or two)
        if not trials:
            break
        seen.update(signature(o['cards']) for o in trials)
        panel = evaluate([base]+trials, stage, 16)
        scores = panel['overall']['wins']
        local = panel['matchups'][weak]['wins']
        eligible = [i for i in range(len(scores)) if local[i] >= local[0]]
        idx = max(eligible, key=lambda i: (scores[i], local[i], -i))
        if scores[idx] <= scores[0]:
            idx = 0
        history.append(dict(target=panel['matchups'][weak]['name'], index=idx, panel=panel))
        base = panel['options'][idx]
    report = dict(original=original, source_index=first, rounds=history, fixed=fixed,
                  policy=result['policy'], recommended=False, selected=original)
    if signature(base['cards']) != signature(original['cards']):
        check = evaluate([original,base], 3, max(32, min(128,result['count'])))
        pair = check['overall']['comparisons'][0]
        report.update(validation=check, delta=-pair['delta_pp'],
                      interval=[-x for x in reversed(pair['ci_pp'])])
        report['declines'] = [m['name'] for m in check['matchups']
                              if m['wins'][1] < m['wins'][0]]
        if report['interval'][0] > 0:
            report.update(recommended=True, selected=base)
    return report
