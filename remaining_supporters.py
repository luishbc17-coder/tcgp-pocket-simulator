"""Effects and policy for the remaining standard Supporters."""
from collections import Counter

TEXTS = {'Brock': ('brock', ('Take a [ F ] Energy from your Energy Zone and attach it to Golem or Onix.',)),
 'Team Galactic Grunt': ('team_galactic_grunt',
                         ('Put 1 random Glameow, Stunky, or Croagunk from your deck into your hand.',)),
 'Kiawe': ('kiawe',
           ('Choose 1 of your Alolan Marowak or Turtonator. Take 2 [ R ] Energy from your Energy Zone and '
            'attach it to that Pokémon. Your turn ends.',)),
 'Lana': ('lana',
          ("You can use this card only if you have Araquanid in play. Switch in 1 of your opponent's "
           'Benched Pokémon to the Active Spot.',)),
 'Mallow': ('mallow',
            ('Heal all damage from 1 of your Shiinotic or Tsareena. If you do, discard all Energy from '
             'that Pokémon.',)),
 'Fisher': ('fisher',
            ('Flip 3 coins. For each heads, a [ W ] Pokémon is chosen at random from your discard pile and '
             'put into your hand.',)),
 'Whitney': ('whitney',
             ('Heal 60 damage from 1 of your Miltank, and it recovers from being Asleep, Paralyzed, and '
              'Confused.',)),
 'Marlon': ('marlon', ('Heal 70 damage from 1 of your Carracosta or Jellicent.',)),
 'Fantina': ('fantina',
             ('Take a [ P ] Energy from your Energy Zone and attach it to each of your Drifblim and '
              'Mismagius.',)),
 'Juggler': ('juggler',
             ('You can use this card only if your Pokémon in play have 3 or more different types of Energy '
              'attached. Move all Energy from each of your Benched Pokémon to your Active Pokémon.',)),
 'Piers': ('piers',
           ('You can use this card only if you have Galarian Obstagoon in play. Discard 2 random Energy '
            "from your opponent's Active Pokémon.",)),
 'Team Star Grunt': ('team_star_grunt',
                     ("Discard a random Energy from among the Energy attached to all of your opponent's "
                      'Pokémon that have an Ability.',)),
 'Calem': ('calem',
           ("Draw a card for each Mega Evolution Pokémon ex in play (both yours and your opponent's) .",)),
 'Psychic': ('psychic',
             ('You can use this card only if your Pokémon in the Active Spot has the Psychic attack. '
              "Choose 1 of your opponent's Benched Pokémon and move a random Energy from it to your "
              "opponent's Active Pokémon.",)),
 "Team Rocket's Master Plan": ('team_rockets_master_plan',
                               ("Your opponent's Active Pokémon is now Confused. Flip a coin. If tails, "
                                'your Active Pokémon is now also Confused.',)),
 'Rising Star': ('rising_star',
                 ('You can use this card only if you have 3 or more different Pokémon types in play. '
                  'Switch your Active Pokémon with 1 of your Benched Pokémon.',))}

EFFECTS = frozenset(effect for effect, _ in TEXTS.values())
HEAL_TARGETS = {
    'mallow': ('Shiinotic', 'Tsareena'),
    'whitney': ('Miltank',),
    'marlon': ('Carracosta', 'Jellicent'),
}
ZONE_TARGETS = {
    'brock': (('Golem', 'Onix'), 'fighting', 1),
    'kiawe': (('Alolan Marowak', 'Turtonator'), 'fire', 2),
    'fantina': (('Drifblim', 'Mismagius'), 'psychic', 1),
}
GALACTIC_NAMES = ('Glameow', 'Stunky', 'Croagunk')


def named(player, names):
    return [m for m in player.all_in_play() if m.card.kind == 'pokemon' and m.card.name in names]


def heals(effect, player):
    return [m for m in named(player, HEAL_TARGETS[effect])
            if m.damage or (effect == 'whitney' and m.status in ('asleep', 'paralyzed', 'confused'))]


def pokemon_types(player):
    return {kind for m in player.all_in_play() if m.card.kind == 'pokemon'
            for kind in (m.card.element, m.card.second_type) if kind}


def energy_types(player):
    return {kind for m in player.all_in_play() for kind in m.energy}


def galactic_matches(card):
    return card.kind == 'pokemon' and card.name in GALACTIC_NAMES


def water_discard(player):
    return [j for j, c in enumerate(player.discarded_pokemon) if c.kind == 'pokemon' and c.has_type('water')]


def star_energy(foe):
    return [(m, j) for m in foe.all_in_play() if m.ability for j in range(len(m.energy))]


def mega_count(player, foe):
    return sum(m.card.is_mega_ex for side in (player, foe) for m in side.all_in_play())


def play_remaining(b, card, target, selected_card, option, error):
    """Validate against public state, then resolve and commit a Supporter once."""
    i = b.current
    p, foe = b.players[i], b.players[1-i]
    e = card.effect
    if card.kind != 'supporter' or selected_card is not None or option is not None:
        raise error(f'{card.name}: requires a Supporter with no card/option choice')

    def need(condition, message):
        if not condition:
            raise error(f'{card.name}: {message}')

    def choose(candidates, key=None):
        need(bool(candidates), 'no eligible target')
        if target is None:
            return max(candidates, key=key) if key else candidates[0]
        need(any(target is m for m in candidates), 'ineligible target')
        return target

    def untargeted():
        need(target is None, 'no target choice')

    def commit():
        p.hand.remove(card)
        p.supporter_used = True

    def log(detail):
        b.log.append(f'P{i} {card.name}: {detail}')

    if e in ZONE_TARGETS:
        names, kind, amount = ZONE_TARGETS[e]
        eligible = named(p, names)
        if e == 'fantina':
            untargeted()
            need(bool(eligible), 'no eligible Pokémon')
            targets = eligible
        else:
            targets = [choose(eligible)]
        commit()
        for m in targets:
            for _ in range(amount):
                if b.finished:
                    break
                b._zone_attach(i, m, kind, card.name)
    elif e in HEAL_TARGETS:
        m = choose(heals(e, p), lambda x: (x.damage, x is p.active))
        commit()
        amount = m.damage if e == 'mallow' else min(m.damage, 60 if e == 'whitney' else 70)
        m.damage -= amount
        if e == 'mallow' and amount:
            p.energy_discard.update(m.energy)
            m.energy.clear()
            b._refresh_soothing_wind(i)
        if e == 'whitney' and m.status in ('asleep', 'paralyzed', 'confused'):
            m.set_special_status('')
        log(f'heals {amount} damage from {m.card.name}')
    elif e == 'team_galactic_grunt':
        untargeted()
        need(bool(p.deck), 'deck is empty')
        commit()
        indices = [j for j, c in enumerate(p.deck) if galactic_matches(c)]
        if indices and len(p.hand) < 10:
            found = p.deck.pop(b.rng.choice(indices))
            p.hand.append(found)
            log(f'finds {found.name}')
        else:
            log('no eligible card added')
    elif e in ('lana', 'rising_star'):
        owner = foe if e == 'lana' else p
        if e == 'lana':
            need(bool(named(p, ('Araquanid',))), 'requires your Araquanid in play')
        else:
            need(len(pokemon_types(p)) >= 3, 'requires three different Pokémon types')
        need(owner.active is not None, 'no Active Pokémon to switch')
        m = choose(owner.bench)
        commit()
        old = owner.active
        old.clear_active_effects()
        owner.bench.pop(next(j for j, x in enumerate(owner.bench) if x is m))
        b._move_to_active(owner, m)
        owner.bench.append(old)
        log(f'switches {old.card.name} -> {m.card.name}')
    elif e == 'fisher':
        untargeted()
        need(bool(water_discard(p)), 'no Water Pokémon in discard')
        commit()
        heads = sum(b._effect_coin(i, card.name) for _ in range(3))
        found = []
        for _ in range(min(heads, len(water_discard(p)), 10-len(p.hand))):
            c = p.discarded_pokemon.pop(b.rng.choice(water_discard(p)))
            p.hand.append(c)
            found.append(c.name)
        log(f'{heads}/3 heads; recovers {", ".join(found) if found else "none"}')
    elif e == 'juggler':
        untargeted()
        need(p.active and len(energy_types(p)) >= 3 and any(m.energy for m in p.bench),
             'requires three distinct attached Energy types in play and Benched Energy')
        commit()
        moved = [kind for m in p.bench for kind in m.energy]
        for m in p.bench:
            m.energy.clear()
        p.active.energy.extend(moved)
        b._refresh_soothing_wind(i)
        log(f'moves {len(moved)} Energy from Bench to {p.active.card.name}')
    elif e == 'piers':
        untargeted()
        need(named(p, ('Galarian Obstagoon',)) and foe.active and foe.active.energy,
             'requires your Galarian Obstagoon and Energy on the opposing Active')
        commit()
        discarded = [foe.active.energy.pop(b.rng.randrange(len(foe.active.energy)))
                     for _ in range(min(2, len(foe.active.energy)))]
        foe.energy_discard.update(discarded)
        log(f'discards {", ".join(discarded)} Energy from {foe.active.card.name}')
    elif e == 'team_star_grunt':
        untargeted()
        options = star_energy(foe)
        need(bool(options), 'no Energy attached to opposing Pokémon with an Ability')
        commit()
        m, j = b.rng.choice(options)
        removed = m.energy.pop(j)
        foe.energy_discard[removed] += 1
        log(f'discards {removed} Energy from {m.card.name}')
    elif e == 'calem':
        untargeted()
        count = mega_count(p, foe)
        need(count and p.deck, 'requires a Mega Evolution Pokémon ex and cards in deck')
        commit()
        before = len(p.hand)
        b.draw(i, count)
        log(f'draws {len(p.hand)-before} for {count} Mega Evolution Pokémon ex')
    elif e == 'psychic':
        need(p.active and any(a.name == 'Psychic' for a in b.available_attacks(p.active, p.all_in_play())) and foe.active,
             'requires your Active to have the Psychic attack and an opposing Active')
        m = choose([x for x in foe.bench if x.energy])
        commit()
        moved = m.energy.pop(b.rng.randrange(len(m.energy)))
        foe.active.energy.append(moved)
        b._refresh_soothing_wind(1-i)
        log(f'moves {moved} Energy from {m.card.name} to opposing Active {foe.active.card.name}')
    elif e == 'team_rockets_master_plan':
        untargeted()
        need(p.active and foe.active, 'requires both Active Pokémon')
        commit()

        def confuse(owner):
            side = b.players[owner]
            if not b._special_condition_shield(side, side.active):
                side.active.set_special_status('confused')
                log(f'P{owner} {side.active.card.name} now Confused')

        confuse(1-i)
        if not b._effect_coin(i, card.name):
            confuse(i)
    b.log.append(f'P{i} plays {card.name}')
    if e == 'kiawe':
        b.end_turn()


def _attack_value(policy, b, mon, defender, energies=None):
    if not mon or not defender or not mon.can_attack:
        return 0
    if energies is None:
        energies = mon.energy
    from dataclasses import replace
    copy = replace(mon, energy=list(energies))
    p = b.players[b.current]
    ready = [atk for atk in b.available_attacks(mon, p.all_in_play())
             if b.can_pay_energy(copy, atk, defender, attack_supporter=p.active_damage_supporter)]
    return max((policy.attack_utility(copy, defender, p.bench, atk) for atk in ready), default=0)


def _energy_gain(b, player, mon, types, consume=()):
    """Reward progress toward attacks, including the next evolution in own hand."""
    before = Counter(mon.energy)
    after = before.copy()
    after.update(types)
    after.subtract(consume)
    feasible_types = set(player.energy_types) | set(types) | set(mon.energy)
    attacks = [(a, 0) for a in b.available_attacks(mon, player.all_in_play())]
    for c in player.hand:
        if c.kind == 'pokemon' and c.stage == mon.card.stage+1 and c.evolves_from == mon.card.name:
            attacks.extend((a, 1) for a in c.attacks)
    def gap(owned, attack):
        typed = Counter(k for k in attack.cost if k != 'colorless')
        if not typed.keys() <= feasible_types:
            return 99
        return max(sum((typed-owned).values()), len(attack.cost)-owned.total(), 0)
    return max(((gap(before, a)-gap(after, a)) * (12 + a.damage / 22) - evo*5
                for a, evo in attacks), default=0)


def choose_remaining(policy, b, *, phase):
    """Policy uses public board/discard and own known hand/starting roster only."""
    i = b.current
    p, foe = b.players[i], b.players[1-i]
    if not b._in_turn or b.finished or p.trainer_locked or p.supporter_used:
        return
    choices = []
    for card in p.playable_hand():
        e = card.effect
        if e not in EFFECTS:
            continue
        if phase == 'search':
            if e == 'team_galactic_grunt' and p.deck and len(p.bench) < 3:
                known = policy._search_roster_unaccounted(p)
                if any(galactic_matches(c) for c in known):
                    choices.append((25, card, None))
            elif e == 'calem' and p.deck:
                draw = min(mega_count(p, foe), 11-len(p.hand), len(p.deck))
                if draw >= 2 or (draw and len(p.hand) <= 3):
                    choices.append((12*draw, card, None))
            continue
        if e in ZONE_TARGETS:
            names, kind, count = ZONE_TARGETS[e]
            targets = named(p, names)
            if not targets:
                continue
            def gain(mon):
                estimate = _energy_gain(b, p, mon, (kind,)*count)
                return estimate + (5 if estimate > 0 and mon is p.active and e != 'kiawe' else 0)
            if e == 'fantina':
                score = sum(max(0, gain(m)) for m in targets)
                if score:
                    choices.append((score, card, None))
            else:
                mon = max(targets, key=gain)
                score = gain(mon)
                if e == 'kiawe':
                    value = _attack_value(policy, b, p.active, foe.active)
                    if value >= 20 or (p.active and (p.active.poisoned or p.active.burned)
                                       and p.active.max_hp-p.active.damage <= 20):
                        continue
                    score -= 7
                if score >= 10:
                    choices.append((score, card, mon))
        elif e in HEAL_TARGETS:
            for m in heals(e, p):
                amount = m.damage if e == 'mallow' else min(m.damage, 60 if e == 'whitney' else 70)
                score = amount / 1.6
                if m is p.active:
                    score += 5
                if e == 'mallow':
                    score -= 13*len(m.energy)
                    if m is p.active and _attack_value(policy, b, m, foe.active) > _attack_value(policy, b, m, foe.active, []):
                        score -= 25
                if e == 'whitney' and m.status in ('asleep','paralyzed','confused'):
                    score += 24
                if score >= 19:
                    choices.append((score, card, m))
        elif e == 'fisher':
            eligible = water_discard(p)
            bench_empty = len(p.bench) < 3 and not any(c.kind == 'pokemon' and c.stage == 0 for c in p.hand)
            if eligible and (bench_empty or len(p.hand) <= 3):
                choices.append((12+4*min(3,len(eligible)), card, None))
        elif e == 'juggler' and p.active and len(energy_types(p)) >= 3:
            moved = [kind for m in p.bench for kind in m.energy]
            if moved:
                score = (_attack_value(policy, b, p.active, foe.active, p.active.energy+moved)
                         - _attack_value(policy, b, p.active, foe.active))
                if score >= 24:
                    choices.append((score, card, None))
        elif e == 'piers' and named(p, ('Galarian Obstagoon',)) and foe.active and foe.active.energy:
            choices.append((16+12*min(2,len(foe.active.energy)), card, None))
        elif e == 'team_star_grunt':
            eligible = star_energy(foe)
            if eligible:
                score = 8 + 24*sum(m is foe.active for m,_ in eligible)/len(eligible)
                if score >= 18 or len(p.hand) <= 3:
                    choices.append((score, card, None))
        elif e == 'lana' and foe.active and named(p, ('Araquanid',)):
            old = _attack_value(policy, b, p.active, foe.active)
            for m in foe.bench:
                gain = _attack_value(policy, b, p.active, m)-old
                gain += min(20, 10*max(0, len(foe.active.energy)-len(m.energy)))
                if gain >= 20:
                    choices.append((gain, card, m))
        elif e == 'rising_star' and p.active and len(pokemon_types(p)) >= 3:
            old = policy._switch_attack_value(b, p.active)
            for m in p.bench:
                gain = policy._switch_attack_value(b, m, replacing=True)-old
                if gain >= 24:
                    choices.append((gain, card, m))
        elif e == 'psychic' and p.active and foe.active and any(a.name=='Psychic' for a in b.available_attacks(p.active, p.all_in_play())):
            ready = [a for a in b.available_attacks(p.active, p.all_in_play()) if a.name=='Psychic'
                     and b.can_pay_energy(p.active, a, foe.active, attack_supporter=p.active_damage_supporter)]
            if ready and p.active.can_attack:
                from dataclasses import replace
                old = max(policy.attack_utility(p.active, foe.active, p.bench, a) for a in ready)
                for m in foe.bench:
                    if not m.energy:
                        continue
                    # Publicly known energy colors. Do not use the RNG to preview the outcome.
                    scores = []
                    for kind in m.energy:
                        upgraded = replace(foe.active, energy=foe.active.energy+[kind])
                        scores.append(max(policy.attack_utility(p.active, upgraded, p.bench, a) for a in ready))
                    score = min(scores)-old
                    if score >= 18 and min(scores) >= foe.active.max_hp-foe.active.damage:
                        choices.append((min(90, score+20), card, m))
        elif e == 'team_rockets_master_plan' and p.active and foe.active:
            if (foe.active.status or b._special_condition_shield(foe, foe.active) or not foe.active.energy):
                continue
            real_attack = _attack_value(policy, b, p.active, foe.active)
            shielded = b._special_condition_shield(p, p.active) or p.active.status=='confused'
            if not shielded and real_attack >= 20:
                continue
            choices.append((21,card,None))
    if choices:
        _, card, target = max(choices, key=lambda item: item[0])
        b.play_trainer(card, target=target)
