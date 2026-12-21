"""Generate testable interactions from compiled effects, without preset lists."""


def links(team, zone):
    """Yield (trainer effect or None, explanation), strongest interactions first."""
    for c in team:
        effects = {a.effect for a in c.attacks}
        if 'lightning' in zone and 'lightning_each_plus_20' in effects and c.has_type('lightning'):
            yield 'electric_generator', f'Com {c.name} no Banco, se sair cara, anexe uma Energia Elétrica a ele para ganhar 20 de dano.'
        if 'fire' in zone and 'fire_extra_2_plus_60' in effects and c.has_type('fire'):
            yield 'flame_patch', f'Com {c.name} no Ativo, recupere Fogo do descarte para chegar a quatro Energias de Fogo e ganhar 60 de dano.'
        if 'fighting' in zone and 'extra_fighting_plus_50' in effects:
            yield 'dawn_move_energy', f'Transfira uma Energia de Luta do Banco para {c.name} no Ativo. A terceira dá mais 50 de dano.'
        if c.ability == 'snowy_terrain' and c.stage == 1:
            yield 'elegant_cape', f'Com 30 PS extras, {c.name} pode ficar mais tempo no Ativo e causar 10 de dano ao Ativo rival a cada checagem.'
        if c.ability == 'aqua_charge' and 'water' in zone:
            yield 'irida', f'{c.name} anexa Água a si mesmo e passa a poder recuperar até 40 PS com essa cura.'
    for c in team:
        if c.ability == 'legendary_drive' and 'lightning' in zone and any(
                a.effect == 'lightning_each_plus_20' for a in c.attacks):
            yield None, f'Ao colocar {c.name} no Banco pela mão, você pode trazê-lo ao Ativo e reunir nele as Energias do seu campo. Cada Elétrica vale mais 20 de dano.'
        if c.ability == 'legendary_pulse':
            yield None, f'Mantenha {c.name} no Ativo no fim do seu turno para comprar uma carta extra.'
        if c.ability == 'snowy_terrain':
            yield None, f'Enquanto {c.name} estiver no Ativo, o Ativo rival recebe 10 de dano a cada checagem.'
    for source in team:
        element = {'ice_maker':'water', 'electrocreation':'lightning'}.get(source.ability)
        if element and element in zone:
            for target in team:
                if target.name != source.name and target.has_type(element) and any(
                        len(a.cost) >= 2 and set(a.cost) <= set(zone) | {'colorless'} for a in target.attacks):
                    yield None, f'No Banco, {source.name} pode usar a habilidade para dar Energia extra a {target.name} no Ativo.'
        for target in team:
            if source.name == target.name:
                continue
            if source.ability == 'volt_charge' and 'lightning' in zone and any(
                    a.effect == 'lightning_each_plus_20' for a in target.attacks):
                yield 'dawn_move_energy', f'{source.name} gera Energia Elétrica no Banco. Mova uma para {target.name} no Ativo para somar 20 de dano.'
    for c in team:
        if c.stage == 1:
            yield 'elegant_cape', f'{c.name} é de Estágio 1 e recebe 30 PS extras ao equipar esta carta.'
        if c.has_type('water') and 'water' in zone:
            yield 'irida', f'Com Água anexada, {c.name} pode recuperar até 40 PS junto com outros Pokémon que tenham Água.'


def weights_for(team, zone, weights):
    # Only change proposal generation. Never add points to a match result.
    effects = dict.fromkeys(effect for effect, _ in links(team, zone) if effect)
    return {**weights, **{effect: 11-i for i, effect in enumerate(list(effects)[:2])}}


def explain(cards, focus, role, energy, get):
    ordered = [get(cid)[0] for cid in dict.fromkeys([*focus, *role, *cards]) if cid in cards]
    team = [c for c in ordered if c.kind == 'pokemon']
    trainers = {c.effect:c.name for c in ordered if c.kind != 'pokemon'}
    for effect, text in links(team, energy):
        if effect is None:
            return text
        if effect in trainers:
            return trainers[effect] + ' — ' + text
    return ''
