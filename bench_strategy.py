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


def templates(fixed, energy, get, source_ids):
    """Retain the reference's entire evolution line and the user's fixed cards."""
    from meta_decks import DECKS
    from deck_lab import _compatible_reference
    for slug, deck in DECKS.items():
        if not slug.startswith('c2_') or not any(s in deck['cards'] for s in source_ids):
            continue
        cards = _compatible_reference(deck, get, energy)
        if not cards:
            continue
        cards = dict(cards)
        for cid, n in fixed.items():
            cards[cid] = max(n, cards.get(cid, 0))
        while sum(cards.values()) > 20:
            flex = [k for k in cards if cards[k] > fixed.get(k, 0)
                    and get(k)[0].kind != 'pokemon'
                    and get(k)[0].effect not in ('rare_candy', 'research', 'pokeball')]
            if not flex:
                break
            drop = max(flex, key=lambda k: (cards[k], k))
            cards[drop] -= 1
            if not cards[drop]:
                del cards[drop]
        if sum(cards.values()) == 20 and valid(cards, fixed, energy, get, source_ids):
            yield cards, receivers(cards, energy, get, source_ids)


def reason(source_ids, role, get):
    donors = ', '.join(get(k)[0].name for k in source_ids)
    targets = ', '.join(get(k)[0].name for k in role)
    return (f'Comece com {donors} no Ativo. Use o ataque para colocar Água no Banco '
            f'e preparar o ataque de {targets}.')
