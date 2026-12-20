"""Explore new Basic Pokémon with paired screening and a fresh confirmation."""
from collections import Counter

import builder12
import lab11
from battle_engine import UnsupportedEffect, RuleError, validate_deck
from gameplay_catalog import compile_card
from matchup_compatibility import load_compiled_deck


def discover(options, base, fixed, catalog):
    counts = Counter(base['cards'])
    zone = base['energy_types']
    if sum(counts.values()) != 20 or not counts >= Counter(fixed):
        raise ValueError('Invalid base')
    known = {catalog[i]['name'].casefold() for opt in options for i in opt['cards']}
    cuts = [i for i in sorted(counts) if counts[i] > fixed.get(i, 0)
            and catalog[i]['type'] == 'Trainer'
            and compile_card(catalog[i]).effect not in ('research', 'pokeball', 'rare_candy', 'fossil')]
    if not cuts:
        return []
    cut = max(cuts, key=lambda i: (counts[i], -sum(i in o['cards'] for o in options)))
    cards = list(catalog.values())
    groups = {'Energia': [], 'Suporte': [], 'Ataque rápido': []}
    for i, raw in catalog.items():
        if (raw.get('type') != 'Pokémon' or raw.get('stage') != 'Basic'
                or raw['name'].casefold() in known):
            continue
        try:
            mon = compile_card(raw)
        except (UnsupportedEffect, RuleError):
            continue
        attacks = [a for a in mon.attacks if set(a.cost) <= set(zone) | {'colorless'}]
        if mon.kind != 'pokemon' or mon.stage or not attacks:
            continue
        effects = {a.effect for a in attacks if len(a.cost) <= 2}
        rating = mon.hp - 15*mon.retreat - 30*(mon.points-1)
        if (('water' in zone and effects.intersection({'zone_water_to_two_bench', 'zone_water_one_bench'}))
                or ('psychic' in zone and 'zone_psychic_to_two_bench' in effects)):
            groups['Energia'].append((rating, i))
        if (mon.ability in ('legendary_pulse', 'strange_singing', 'soothing_wind')
                or 'draw_1' in effects):
            groups['Suporte'].append((rating, i))
        hit = max((a.damage - 15*(len(a.cost)-1) for a in attacks
                   if len(a.cost) <= 2 and a.damage >= 30 and not a.effect), default=0)
        if hit:
            groups['Ataque rápido'].append((rating+4*hit, i))
    trials = []
    for role, pool in groups.items():
        for _, i in sorted(pool, key=lambda row: (-row[0], row[1])):
            name = catalog[i]['name']
            if name.casefold() in known:
                continue
            new = counts - Counter([cut]) + Counter([i])
            opt = dict(name=base['name']+' + '+name, cards=dict(new), energy_types=list(zone))
            try:
                validate_deck(load_compiled_deck(opt, cards), tuple(zone))
            except (ValueError, UnsupportedEffect, RuleError):
                continue
            known.add(name.casefold())
            trials.append(dict(role=role, removed=catalog[cut]['name'], added=name, option=opt))
            break
    return trials


def explore(raw, result, fixed, progress=None):
    import json
    data, _ = lab11.read_snapshot(lab11.unpack(raw)[0])
    catalog = {c['id']: c for c in json.loads(data['cards.json'])}
    wins = result['overall']['wins']
    index = wins.index(max(wins))
    base = result['options'][index]
    trials = discover(result['options'], base, fixed, catalog)
    report = dict(source=index, original=base, fixed=fixed, trials=trials,
                  recommended=False, selected=base, screens=[])
    seed = result['seed']
    sign = 1 if seed <= 10**10-8000000 else -1

    def play(options, step, n):
        if progress:
            progress(step)
        return builder12.isolated(raw, dict(options=options, rivals=result['rivals'],
            count=n, seed=seed+sign*step*1000000))

    best = 0
    for start in range(0, len(trials), 2):
        batch = trials[start:start+2]
        run = play([base]+[t['option'] for t in batch], 5+start//2, 16)
        report['screens'].append(run)
        scores = run['overall']['wins']
        for k, trial in enumerate(batch, 1):
            trial.update(wins=scores[k], baseline=scores[0], games=run['overall']['games'])
            delta = scores[k]-scores[0]
            if delta > best:
                best = delta
                report['winner'] = start+k-1
    if best:
        option = trials[report['winner']]['option']
        check = play([base,option], 7, max(32, result['count']))
        pair = check['overall']['comparisons'][0]
        report.update(validation=check, delta=-pair['delta_pp'],
                      interval=[-x for x in reversed(pair['ci_pp'])])
        if report['interval'][0] > 0:
            report.update(recommended=True, selected=option)
    return report
