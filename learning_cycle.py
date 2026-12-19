"""Deterministic sampling and independent evidence checks for the action lab."""
from collections import Counter
from hashlib import sha256
from training_center import identity, signature

NAMES = dict(energy='Energia', retreat='Recuo', supporter='Apoiadores', tactic='Táticas')


def partition(groups):
    # Same seed stays together, regardless of the number of alternatives.
    def reserved(key):
        return int(sha256(str(key[2]).encode()).hexdigest(), 16) % 3 == 0
    return ({k:v for k,v in groups.items() if not reserved(k)},
            {k:v for k,v in groups.items() if reserved(k)})


def coverage(labels):
    from action_adaptive import _rows
    return {kind:_rows(labels, kind) for kind in NAMES}


def schedule(buckets, counts, size):
    """Balance decision families, then rotate compatible effects within each."""
    variants = {}
    for b in dict.fromkeys(buckets):
        variants.setdefault(b.split(':')[0], []).append(b)
    used = Counter()
    for _ in range(size):
        # Every family gets a turn. Large deficits receive up to 3x the budget.
        k = min(variants, key=lambda x: (used[x]*(1+min(2,counts[x]/100)),counts[x]))
        yield variants[k][used[k] % len(variants[k])]
        used[k] += 1


def builder_lists(memory):
    out = {}
    for r in memory.get('records', []):
        d = identity(dict(name='Montador', cards=r['cards'], energy_types=r['energy_types']))
        if sum(d['cards'].values()) == 20:
            key = signature(d)
            d['name'] = 'Montador · ' + ', '.join(r.get('focus_ids',[])) + ' · ' + key[:6]
            out[key] = d
    return out


def verdict(report):
    if report['validation_previously_seen']:
        return 'Exploratório · há listas já registradas na memória'
    for h in (report['holdout'], report.get('champion_holdout')):
        if h is None:
            continue
        if h['errors']:
            return 'Incompleto · erros de simulação'
        for key in ('learned_vs_strategic','learned_vs_champion'):
            c = h['comparisons'].get(key)
            if not c or not c['paired']:
                return 'Incompleto · faltam partidas pareadas'
            if c['lower'] <= 0 or (key=='learned_vs_strategic' and c['delta']<.05):
                return 'Ganho ainda não demonstrado'
    return 'Meta atingida nesta rodada · confirme com novas sementes'
