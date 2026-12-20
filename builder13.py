"""Screen substitutions on existing lists, then test on a disjoint panel."""
from statistics import mean

import builder12


def propose(result, fixed, catalog):
    options = result['options']
    wins = result['overall']['wins']
    best = max(range(len(options)), key=wins.__getitem__)
    base = options[best]
    cards = base['cards']
    if any(cards.get(k, 0) < n for k, n in fixed.items()):
        return []
    panel = [(o['cards'], w) for o, w in zip(options, wins)
             if o['energy_types'] == base['energy_types']]
    seen = [o['cards'] for o in options]
    cuts, adds = [], []
    for cid in sorted(set().union(*(deck for deck, _ in panel))):
        if catalog[cid]['type'] != 'Trainer':
            continue
        n = cards.get(cid, 0)
        # Compare the marginal copy only when both groups are observed.
        for qty, pool in ((n, cuts), (n+1, adds)):
            if qty <= fixed.get(cid, 0) or qty > 2:
                continue
            yes = [w for deck, w in panel if deck.get(cid, 0) >= qty]
            no = [w for deck, w in panel if deck.get(cid, 0) < qty]
            if yes and no:
                pool.append((mean(yes)-mean(no), cid))
    ranked = sorted((loss-gain, out, inc) for loss, out in cuts for gain, inc in adds)
    trials = []
    for _, out, inc in ranked:
        if catalog[out]['name'] == catalog[inc]['name']:
            continue
        trial = dict(cards)
        trial[out] -= 1
        if not trial[out]:
            del trial[out]
        trial[inc] = trial.get(inc, 0)+1
        if trial in seen or sum(q for k, q in trial.items()
                                if catalog[k]['name'] == catalog[inc]['name']) > 2:
            continue
        seen.append(trial)
        option = dict(name=f"{catalog[out]['name']} → {catalog[inc]['name']}",
                      cards=trial, energy_types=base['energy_types'])
        trials.append(dict(removed=out, added=inc, option=option))
        if len(trials) == 2:
            break
    return trials


def confirm(raw, result, fixed, catalog):
    trials = propose(result, fixed, catalog)
    if not trials:
        raise ValueError('Nenhuma troca elegível')
    wins = result['overall']['wins']
    best = max(range(len(wins)), key=wins.__getitem__)
    options = [result['options'][best]] + [t['option'] for t in trials]
    seed = result['seed']
    fresh = seed + (1000000 if seed <= 10**10-1000000 else -1000000)
    check = builder12.isolated(raw, dict(options=options, rivals=result['rivals'],
                                         count=result['count'], seed=fresh))
    changes = []
    for pair in check['overall']['comparisons']:
        if pair['a'] != 0:
            continue
        lo, hi = pair['ci_pp']
        changes.append(dict(index=pair['b'], delta_pp=-pair['delta_pp'],
                            ci_pp=[-hi, -lo], supported=hi < 0))
    return dict(source_seed=seed, source_index=best, fixed=fixed, trials=trials,
                changes=changes, validation=check)
