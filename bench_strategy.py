"""Deck construction for an opener that sends Water energy to the Bench."""

GIFTS = {'zone_water_one_bench', 'turbo_shark'}


def sources(fixed, energy, get):
    if 'water' not in energy:
        return ()
    return tuple(cid for cid in fixed if any(a.effect in GIFTS for a in get(cid)[0].attacks))


def receivers(cards, energy, get, source_ids):
    """Conservative shortlist. Exclude weak fillers and same-name donors."""
    names = {get(cid)[0].name for cid in source_ids}
    water_only = all(any(a.effect == 'turbo_shark' for a in get(cid)[0].attacks)
                     for cid in source_ids)
    result = []
    for cid in cards:
        c = get(cid)[0]
        if c.kind != 'pokemon' or c.name in names or (water_only and not c.has_type('water')):
            continue
        for a in c.attacks:
            if len(a.cost) < 2 or not set(a.cost) <= {*energy, 'colorless'}:
                continue
            if 'water' not in a.cost and 'colorless' not in a.cost:
                continue
            damage = {'water_snipe_130_discard': 130, 'family_punch': a.damage + 40}.get(a.effect, a.damage)
            if damage >= 90:
                result.append(cid)
                break
    return tuple(sorted(result))


def valid(cards, fixed, energy, get, source_ids):
    if not source_ids:
        return True
    if not receivers(cards, energy, get, source_ids):
        return False
    mons = sum(q for cid, q in cards.items() if get(cid)[0].kind == 'pokemon')
    for effect, cap in [('pokemon_communication', int(mons >= 5)), ('misty', 1)]:
        count = sum(q for cid, q in cards.items() if get(cid)[0].effect == effect)
        pinned = sum(q for cid, q in fixed.items() if get(cid)[0].effect == effect)
        if count > max(pinned, cap):
            return False
    return True


def partners(fixed, energy, get, source_ids, species, line, basics, trainers, weights):
    """Enumerate compatible attackers and construct their evolution lines from cards."""
    from deck_lab import _fill
    pool = [c for c in trainers if c.effect not in ('misty','pokemon_communication')]
    pinned = receivers(fixed, energy, get, source_ids)
    if pinned:
        cards = _fill(fixed, energy, get, species, line, basics, pool, weights, 0)
        if cards:
            yield cards, pinned
    ids = [cid for prints in species.values() for cid in prints]
    choices = receivers(ids, energy, get, source_ids)
    # Interleave Basic, Stage 1 and Stage 2. Alternate artwork is not a new plan.
    buckets = [[], [], []]
    for cid in choices:
        card = get(cid)[0]
        if card.stage in (0, 1, 2):
            buckets[card.stage].append(cid)
    for bucket in buckets:
        bucket.sort(key=lambda cid: (-get(cid)[0].hp, cid))
    seen = set()
    for i in range(max(map(len, buckets))):
        for bucket in buckets:
            if i >= len(bucket):
                continue
            cid = bucket[i]
            c = get(cid)[0]
            if c.name in seen or cid in fixed:
                continue
            pins = dict(fixed)
            pins[cid] = min(2, 20 - sum(fixed.values()))
            forms = [pins]
            if c.stage == 2:
                candy = next((t for t in pool if t.effect == 'rare_candy'), None)
                if candy and sum(pins.values()) <= 16:
                    forms.insert(0, {**pins, candy.id: 2})
            for form in forms:
                cards = _fill(form, energy, get, species, line, basics, pool, weights, 0)
                if cards and valid(cards, fixed, energy, get, source_ids):
                    seen.add(c.name)
                    yield cards, receivers(cards, energy, get, source_ids)
                    break
            if len(seen) >= 18:
                return


def reason(source_ids, role, get):
    donors = ', '.join(get(k)[0].name for k in source_ids)
    targets = ', '.join(get(k)[0].name for k in role)
    return (f'Comece com {donors} no Ativo. Use o ataque para colocar Água no Banco '
            f'e preparar o ataque de {targets}.')
