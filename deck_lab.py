"""Exact-ID deck composition and bounded technical opening scenarios.

Recommendations add cards only; opening simulations use the actual simulator
and a passive target, not a substitute for PvP or a metagame model.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import replace
from collections.abc import Mapping

from battle_engine import Attack, Battle, Card, RuleAgent, RuleError, UnsupportedEffect, validate_deck
from gameplay_catalog import compile_card, evolution_line_map
from strategic_cards import TRAINERS, profile
from deck_objectives import OBJECTIVES, energy_review, objective_bonus, focus_summary, objective_eligible
from matchup_compatibility import VALID_ENERGIES

MAX_OPENING_TRIALS = 1024
_SCREEN_GAMES = 16
_SCREEN_CANDIDATES = 12
_SWAP_FINALISTS = 3
_SWAP_GROUPS = (
    ('iono', 'copycat'),
    ('giant_cape', 'elegant_cape'),
)
_SWAP_MARGIN_WINS = 3
SCREEN_RIVALS = ("mega_altaria_greninja", "hoopa_mega_absol", "suicune_baxcalibur")
MAX_FINALIST_GAMES = 40
_HANDLERS = (UnsupportedEffect, RuleError, ValueError, TypeError, KeyError, IndexError)
_PASSIVE = (
    Card('__deck_lab_passive', 'Alvo de treino (não jogável)', 'pokemon',
         hp=10000, points=1, element='colorless', attacks=(Attack('Espera', (), 0),)),
    *(Card(f'__deck_lab_fill_{i}', f'Marcador de treino {i}', 'item') for i in range(18)),
)
_TRAINING_DECK = (_PASSIVE[0], *_PASSIVE)

_ZONES = dict(zip(
    ('grass','fire','water','lightning','psychic','fighting','darkness','metal'),
    ('Planta','Fogo','Água','Elétrico','Psíquico','Lutador','Trevas','Metal')
))
_MODES = (
    ('Busca e evolução', {'pokeball': 11, 'research': 11, 'pokemon_communication': 8,
                         'rare_candy': 10, 'lisia': 5, 'iono': 5, 'serenas_choice': 5}),
    ('Energia e ritmo', {'pokeball': 10, 'research': 10, 'pokemon_communication': 6,
                       'rare_candy': 10, 'misty': 11, 'dawn_move_energy': 7, 'elemental_switch': 6,
                       'leaf': 6, 'x_speed': 6}),
    ('Sustentação e controle', {'pokeball': 10, 'research': 11, 'pokemon_communication': 6,
                               'rare_candy': 10, 'irida': 10, 'eevee_bag': 10, 'giant_cape': 9,
                               'cyrus': 8, 'sabrina': 7, 'red_supporter': 5, 'leaf': 5}),
    ('Pressão e recuperação', {'pokeball': 10, 'research': 11, 'rare_candy': 10,
                               'misty': 10, 'irida': 9, 'eevee_bag': 10, 'giant_cape': 8,
                               'red_supporter': 9, 'cyrus': 8, 'sabrina': 7, 'mars': 6,
                               'dawn_move_energy': 0, 'elemental_switch': 0}),
)
_COMMON = {'pokeball': 11, 'research': 11, 'pokemon_communication': 6, 'rare_candy': 10,
           'leaf': 5, 'x_speed': 4, 'sabrina': 5, 'cyrus': 6, 'giant_cape': 5, 'potion': 4,
           'red_supporter': 3, 'giovanni': 3, 'field_blower': 2, 'iono': 3,
           'misty': 7, 'irida': 6, 'eevee_bag': 7, 'dawn_move_energy': 3, 'elemental_switch': 3}


def _check_trials(trials, seed, maximum=MAX_OPENING_TRIALS):
    if type(trials) is not int or not 1 <= trials <= maximum:
        raise ValueError(f'Use entre 1 e {maximum} simulações.')
    if type(seed) is not int or not 0 <= seed < 2**63:
        raise ValueError('Use uma semente inteira não negativa menor que 2⁶³.')


def _indexes(core, gameplay):
    catalog = {c['id']: c for c in core if c and c.get('id')}
    raw = {c['id']: c for c in gameplay if c and c.get('id')}
    return catalog, raw


def _compiler(catalog, raw):
    cache = {}
    def get(cid):
        if cid not in cache:
            if cid not in catalog:
                cache[cid] = (None, 'Não consta no catálogo de construção.')
            elif cid not in raw:
                cache[cid] = (None, 'Não tem ficha de jogabilidade.')
            else:
                try:
                    card = compile_card(raw[cid])
                    if 'rental' in card.tags:
                        cache[cid] = (None, 'Carta gerada durante a partida; não entra na lista inicial.')
                    else:
                        cache[cid] = (card, '')
                except _HANDLERS as e:
                    cache[cid] = (None, str(e))
        return cache[cid]
    return get


def _energy_tuple(energy):
    if not isinstance(energy, (tuple, list)):
        return ()
    return tuple(energy)


def _energy_valid(energy):
    return (1 <= len(energy) <= 3 and all(isinstance(e,str) and e in VALID_ENERGIES for e in energy)
            and len(set(energy)) == len(energy))


def _shape(counts):
    if not isinstance(counts, Mapping):
        raise ValueError('As cartas devem ser informadas como ID e quantidade.')
    if any(not isinstance(cid,str) or not cid or type(n) is not int or not 1 <= n <= 2
           for cid,n in counts.items()):
        raise ValueError('Cada ID de carta deve ter 1 ou 2 cópias inteiras.')
    return dict(counts)


def _static(counts, energy, get, catalog):
    total = sum(counts.values())
    deck = []
    hard = []
    by_name = Counter()
    for cid,n in sorted(counts.items()):
        card, reason = get(cid)
        shown = (catalog.get(cid) or {}).get('name',cid)
        by_name[shown.casefold()] += n
        if card:
            deck.extend([card]*n)
        else:
            hard.append(f'{shown} ({cid.upper()}): {reason}')
    if total > 20:
        hard.append(f'A lista tem {total}/20 cartas. Remova cópias antes de simular.')
    if not _energy_valid(energy):
        hard.append('Selecione de 1 a 3 tipos de Energia válidos e diferentes.')
    for name,n in by_name.items():
        if n > 2:
            hard.append(f'{name}: {n} cópias do mesmo nome, somando todas as impressões.')
    basics = [c for c in deck if c.kind == 'pokemon' and c.stage == 0]
    pokemon = [c for c in deck if c.kind == 'pokemon']
    # Fossils are Items that become Basic; the engine explicitly treats them
    # as eligible evolutionary predecessors, not guaranteed opening Basics.
    possible_parents = {c.name.casefold() for c in pokemon} | {
        c.name.casefold() for c in deck if c.effect == 'fossil'}
    rare = any(c.effect == 'rare_candy' for c in deck)
    orphaned = sorted({c.name for c in pokemon if c.stage > 0 and c.evolves_from
                       and c.evolves_from.casefold() not in possible_parents})
    if rare:
        custody = [f'Sem predecessor imediato: {", ".join(orphaned)}. Doce Raro só cobre algumas linhas.'] if orphaned else []
    else:
        custody = [f'Sem predecessor imediato: {", ".join(orphaned)}.'] if orphaned else []
    attack_types = sorted({t for c in pokemon for a in c.attacks for t in a.cost if t not in ('colorless', *energy)}) if _energy_valid(energy) else []
    if attack_types:
        translated = ', '.join(_ZONES.get(t,t) for t in attack_types)
        custody.append(f'Há ataques com custo de {translated} fora da Zona manual. Eles dependem de efeitos de Energia; sem esses efeitos, não saem.')
    if total == 20 and not basics and not hard:
        hard.append('O deck precisa de um Pokémon Básico inicial; Item Fóssil não cumpre essa garantia.')
    if not basics and total < 20:
        custody.append('Inclua pelo menos um Pokémon Básico para a abertura.')
    elif 0 < len(basics) <= 3:
        custody.append(f'A lista tem {len(basics)} Básico(s). A abertura garante um, não garante reserva.')
    if _energy_valid(energy) and len(energy)>1:
        custody.append('Com mais de um tipo na Zona, a cor varia. Um ataque de cor específica pode atrasar mesmo com Energia disponível.')
    draft = [f'Lista em construção: {total}/20 cartas.'] if total < 20 else []
    return deck, hard, {'cards_total':total,'supported_copies':len(deck),'basics':len(basics),'pokemon':len(pokemon),
        'trainers':len(deck)-len(pokemon),'issues':hard + draft,'advice':custody,'metrics':{},
        'scope':'Aberturas de três turnos próprios com a IA padrão do simulador, sem pressão adversária. '
                'O motor condiciona a mão inicial de cinco cartas à presença de Básico. '
                'Não é taxa de vitória nem modelo oficial da distribuição da mão.'}


class _OpeningBattle(Battle):
    def __init__(self, *args, focus=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.focus = frozenset(focus)
        self.focus_play = self.focus_attack = self.focus_damage = self.focus_trait = None
        self._focus_attack_snapshot = None
        self._mark_focus_play()
        self.first_attack = self.first_damage = None
        self.reserve_turn = 0 if self.players[0].bench else None
        self.one_basic = not self.players[0].bench

    def _mark_focus_play(self):
        p = self.players[0]
        if self.focus and self.focus_play is None and any(mon.card.id in self.focus for mon in p.all_in_play()):
            self.focus_play = p.turns_taken

    def end_turn(self):
        self._mark_focus_play()
        if self.current == 0 and self.players[0].bench and self.reserve_turn is None:
            self.reserve_turn = self.players[0].turns_taken
        p = self.players[0]
        if self._focus_attack_snapshot and self.focus_damage is None:
            targets, points = self._focus_attack_snapshot
            if any(mon.damage > damage for mon,damage in targets) or p.points > points:
                self.focus_damage = p.turns_taken
        before = len(self.log)
        tracked_snow = (self.focus and p.active and p.active.card.id in self.focus
                        and p.active.ability == 'snowy_terrain' and self.focus_trait is None)
        result = super().end_turn()
        self._mark_focus_play()  # Some abilities evolve during Pokémon Checkup.
        if tracked_snow and 'Pokémon Checkup: P0 Snowy Terrain -> P1 Active +10' in self.log[before:]:
            self.focus_trait = p.turns_taken
        return result

    def _damage_target(self, victim, pokemon, amount, scorer, source, attack_damage=False, *, ability_damage=False):
        before = pokemon.damage if pokemon else 0
        res = super()._damage_target(victim,pokemon,amount,scorer,source,attack_damage,
                                     ability_damage=ability_damage)
        if (victim == 1 and scorer == 0 and self.current == 0 and pokemon
                and pokemon.damage > before):
            turn = self.players[0].turns_taken
            if self.first_damage is None:
                self.first_damage = turn
        return res

    def attack(self, *args, **kwargs):
        own_turn = self.players[0].turns_taken if self.current == 0 else None
        before = sum(m.damage for m in self.players[1].all_in_play())
        points = self.players[0].points
        self._mark_focus_play()
        active = self.players[0].active
        focused = own_turn is not None and active is not None and active.card.id in self.focus
        self._focus_attack_snapshot = ([(mon,mon.damage) for mon in self.players[1].all_in_play()], points) if focused else None
        try:
            res = super().attack(*args, **kwargs)
        finally:
            self._focus_attack_snapshot = None
        if focused and self.focus_attack is None:
            self.focus_attack = own_turn
        if own_turn is not None:
            if self.first_attack is None:
                self.first_attack = own_turn
            after = sum(m.damage for m in self.players[1].all_in_play())
            if self.first_damage is None and (after > before or self.players[0].points > points):
                self.first_damage = own_turn
        return res


def _opening_one(deck, energy, line_map, seed, first, focus=()):
    game = _OpeningBattle(deck, list(_TRAINING_DECK), energy, ('water',),
                          seed=seed, force_first=0 if first else 1, focus=focus)
    policy = RuleAgent(line_map)
    while not game.finished and game.players[0].turns_taken < 3:
        if game.current == 1:
            game.begin_turn()
            game.end_turn()
        else:
            policy.play_turn(game)
    return (game.one_basic, game.reserve_turn, game.first_attack, game.first_damage,
            game.focus_play, game.focus_attack, game.focus_damage, game.focus_trait)


def _observed(rows):
    n = len(rows)
    def rate(check):
        return sum(check(*row) for row in rows)/n if n else None
    d = {'completed':n,'opening_only_one_basic':rate(lambda lone,*_:lone),
         'bench_by_turn_2':rate(lambda _,bench,*rest: bench is not None and bench <= 2)}
    for t in range(1,4):
        for label, k in (('attack', 2), ('damage', 3), ('focus_play', 4), ('focus_attack', 5),
                         ('focus_attack_damage', 6), ('focus_snowy', 7)):
            d[f'{label}_by_turn_{t}'] = rate(lambda *row:row[k] is not None and row[k]<=t)
    return d


def _scenarios(deck, energy, line_map, trials, seed, focus=()):
    # Match seed and first/second schedule across options; input insertion order
    # cannot influence the random order (deck is sorted by exact ID upstream).
    sides = {True:[],False:[]}
    errors = []
    for i in range(trials):
        first = i % 2 == 0
        try:
            sides[first].append(_opening_one(deck,energy,line_map,seed+i,first,focus))
        except _HANDLERS as e:
            if len(errors) < 5:
                errors.append(f'Semente {seed+i} ({"primeiro" if first else "segundo"}): {e}')
    result = _observed(sides[True]+sides[False])
    result.update(trials=trials, failed=trials-result['completed'], seed=seed, errors=errors,
                  first=_observed(sides[True]), second=_observed(sides[False]))
    return result


def _report(counts, energy, catalog, get, raw, trials, seed, line_map=None, focus=()):
    deck,hard,report = _static(counts,energy,get,catalog)
    report['energy_types']=list(energy)
    focal = [get(cid)[0] for cid in dict.fromkeys(focus) if cid in counts and get(cid)[0]
             and get(cid)[0].kind == 'pokemon']
    report['focus_ids'] = [c.id for c in focal]
    report['focus_names'] = sorted({c.name for c in focal})
    report['focus_snowy'] = any(c.ability == 'snowy_terrain' for c in focal)
    if focal:
        qty = Counter(c.name.casefold() for c in deck if c.kind == 'pokemon' or c.effect == 'fossil')
        demands = Counter()
        for card in focal:
            if card.stage and card.evolves_from:
                demands[card.evolves_from.casefold()] += counts[card.id]
        for parent, required in demands.items():
            if qty[parent] < min(2, required):
                report['advice'].append(f'A linha em foco tem {qty[parent]} cópia(s) de {parent.title()} '
                                        f'para {required} evolução(ões) selecionada(s).')
        if not any(c.kind == 'pokemon' and c.stage == 2 for c in deck) and any(c.effect == 'rare_candy' for c in deck):
            report['advice'].append('Doce Raro não tem alvo nesta lista: requer um Pokémon de Estágio 2.')
    if report['cards_total'] != 20 or hard:
        return report
    try:
        validate_deck(deck,energy)
    except RuleError as e:
        report['issues'].append(f'Verificação estrutural do motor: {e}')
        return report
    if line_map is None:
        line_map = evolution_line_map(list(raw.values()))
    m = report['metrics'] = _scenarios(deck,energy,line_map,trials,seed,report["focus_ids"])
    advice=report['advice']
    if m['failed']:
        report['issues'].append(f'{m["failed"]}/{trials} cenários falharam com erro no motor. As taxas usam só os cenários concluídos.')
    if not m['completed']:
        return report
    if m['opening_only_one_basic'] >= .55:
        advice.append('Em mais da metade das aberturas testadas você começou sem reserva. Mais Básicos ou busca podem reduzir a dependência do primeiro Ativo.')
    if m['damage_by_turn_2'] < .55:
        advice.append('O dano demora nestas aberturas. Compare um atacante de custo baixo ou uma linha com menos peças.')
    if m['attack_by_turn_2'] - m['damage_by_turn_2'] >= .25:
        advice.append('Várias aberturas usaram ataques que não causaram dano direto até o segundo turno. Confira se o tempo investido em preparação compensa.')
    a,b=m['first']['damage_by_turn_2'],m['second']['damage_by_turn_2']
    if a is not None and b is not None and b-a >= .2:
        advice.append('Começando em primeiro, o dano até o segundo turno caiu pelo menos 20 pontos percentuais neste ensaio. A falta da anexação manual no primeiro turno pesa.')
    if focal and m['focus_play_by_turn_3'] < .65:
        advice.append(f'O foco entrou em jogo até o 3º turno em só {m["focus_play_by_turn_3"]:.0%} '
                      'das aberturas. Priorize a linha evolutiva e a busca.')
    if focal and any(c.attacks for c in focal) and m['focus_attack_by_turn_3'] < .40:
        advice.append(f'O foco atacou até o 3º turno em {m["focus_attack_by_turn_3"]:.0%}. '
                      'Ataques de outros Pokémon não contam para esse indicador; confira Energia e acesso ao Ativo.')
    if not advice:
        advice.append('A abertura não sinalizou um gargalo pelos critérios testados, mas não mede resistência a pressão nem recuperação. Use partidas completas.')
    return report


def composition_report(counts, energy_types, core, gameplay, *, trials=256, seed=42, focus_ids=()):
    """Inspect even a partial recipe; never synthesize gameplay for unsupported IDs."""
    _check_trials(trials,seed)
    cards = _shape(counts)
    catalog, raw = _indexes(core,gameplay)
    return _report(cards,_energy_tuple(energy_types),catalog,_compiler(catalog,raw),raw,trials,seed,focus=focus_ids)


def _quality(card, energy):
    own = [a for a in card.attacks if all(t == 'colorless' or t in energy for t in a.cost)]
    if not own:
        return -8 if card.kind=='pokemon' else 0
    return max((min(160,a.damage)/16 - 2.4*len(a.cost) for a in own),default=-8) + min(150,card.hp)/100


def _names(counts, get):
    return Counter({name:sum(n for cid,n in counts.items() if get(cid)[0].name.casefold()==name)
                    for name in {get(cid)[0].name.casefold() for cid in counts}})


def _recipes(candidate_decks):
    if isinstance(candidate_decks, Mapping):
        return [candidate_decks] if 'cards' in candidate_decks else list(candidate_decks.values())
    return list(candidate_decks or ())


def _basics(cards, get):
    return [get(cid)[0] for cid, n in cards.items() for _ in range(n)
            if get(cid)[0].kind == 'pokemon' and get(cid)[0].stage == 0]


def _can_pay(card, energy):
    return any(set(a.cost) <= {*energy, 'colorless'} for a in card.attacks)


def _legal(cards, energy, get, *, complete=True):
    if any(q > 2 for q in _names(cards,get).values()):
        return False
    if not complete:
        return sum(cards.values()) <= 20
    try:
        validate_deck([get(cid)[0] for cid,n in sorted(cards.items()) for _ in range(n)], energy)
    except RuleError:
        return False
    return True


def _line_requirements(cards, get, line, *, use_candy=False):
    """Immediate parents and the basic below them, limited to legal name counts."""
    parents = Counter()
    for cid,n in cards.items():
        card = get(cid)[0]
        if card.kind == 'pokemon' and card.stage and card.evolves_from:
            parent = card.evolves_from.casefold()
            ancestor = line.get(parent) if card.stage == 2 else None
            if not (ancestor and use_candy):
                parents[parent] += n
            if ancestor and ancestor.casefold() != parent:
                parents[ancestor.casefold()] += n
    return {name:min(2,n) for name,n in parents.items()}


def _structure(cards, energy, get, line, fixed):
    names = _names(cards,get)
    if any(cards.get(cid,0)<q for cid,q in fixed.items()) or not _legal(cards,energy,get):
        return False
    mons = [get(cid)[0] for cid in cards if get(cid)[0].kind == 'pokemon']
    candy = any(get(cid)[0].effect == 'rare_candy' for cid in cards)
    if any(names[name]<n for name,n in _line_requirements(fixed,get,line,use_candy=candy).items()):
        return False
    if candy and not any(c.stage == 2 for c in mons) and not any(get(cid)[0].effect=='rare_candy' for cid in fixed):
        return False
    reachable = {c.name.casefold() for c in mons if c.stage==0} | {
        get(cid)[0].name.casefold() for cid in cards if get(cid)[0].effect=='fossil'}
    for c in sorted(mons,key=lambda c:c.stage):
        if not c.stage or not c.evolves_from:
            continue
        parent = c.evolves_from.casefold()
        ancestor = line.get(parent)
        if parent not in reachable and not (c.stage==2 and candy and ancestor and ancestor.casefold() in reachable):
            return False
        reachable.add(c.name.casefold())
    return True


def _adapt_reference(fixed, template, get):
    """Only substitute another print if all engine properties match."""
    cards = dict(template)
    for cid,n in fixed.items():
        need = n - cards.get(cid,0)
        if need <= 0:
            continue
        card = get(cid)[0]
        for old in sorted(template):
            if old in fixed or replace(get(old)[0],id=cid) != card:
                continue
            swap = min(need,cards.get(old,0))
            if not swap:
                continue
            cards[old] -= swap
            if not cards[old]:
                del cards[old]
            cards[cid] = cards.get(cid,0) + swap
            need -= swap
            if not need:
                break
        if need:
            return None
    return cards


def _trainer_weight(c, mons, energy, weights):
    effect = c.effect
    if effect in TRAINERS and not profile(c,energy,mons)['roles']:
        return None
    if effect == 'rare_candy' and not any(m.stage == 2 for m in mons):
        return None
    if effect in ('misty','irida') and ('water' not in energy or not any(m.has_type('water') for m in mons)):
        return None
    if effect == 'eevee_bag' and not any(m.evolves_from.casefold() == 'eevee' for m in mons):
        return None
    if effect == 'elemental_switch' and not (set(energy) & {'fire','water','lightning'}):
        return None
    if effect == 'lisia' and not any(m.stage==0 and m.hp<=50 for m in mons):
        return None
    return weights.get(effect,_COMMON.get(effect))


def _fill(fixed, energy, get, species, line, basics, trainers, weights, variation):
    cards = dict(fixed)
    candy_in_draft = any(get(cid)[0].effect=='rare_candy' for cid in fixed)
    required = _line_requirements(fixed,get,line,use_candy=candy_in_draft)
    natural = _line_requirements(fixed,get,line)
    if not candy_in_draft and (sum(fixed.values())+sum(max(0,n-_names(fixed,get)[name]) for name,n in natural.items()))>20:
        # A near-complete draft can sometimes still fit the Basic + Rare Candy.
        candy = next((c for c in trainers if c.effect=='rare_candy'),None)
        if candy and required != _line_requirements(fixed,get,line,use_candy=True) and sum(fixed.values())<20:
            cards[candy.id]=1
            required = _line_requirements(fixed,get,line,use_candy=True)
    used = _names(cards,get)
    # Resolve the chosen line before spending slots elsewhere. Vary the
    # predecessor's moves/ability, not just its alternate art.
    for name,n in sorted(required.items()):
        picks = species.get(name, ())
        if not picks and used[name] < n:
            return None
        for i in range(max(0,n-used[name])):
            cid = picks[(variation + (i if variation == 3 else 0)) % len(picks)]
            cards[cid] = cards.get(cid,0) + 1
            used[name] += 1
    if not _legal(cards,energy,get,complete=False):
        return None
    linked = _basics(cards,get)
    core_mons = [get(cid)[0] for cid in fixed if get(cid)[0].kind=='pokemon']
    # In Pocket a big pile of Basics competes with the intended opener and
    # Poké Ball. A second attacker is a package, not filler in every list.
    if len(linked) < 5 and variation >= 4 and core_mons:
        allowed = [m for m in basics if m.name.casefold() not in used]
        if allowed and sum(cards.values()) < 19:
            pivot = allowed[(variation-4) % len(allowed)]
            cards[pivot.id] = 1
            used[pivot.name.casefold()] = 1
    linked = _basics(cards,get)
    minimum = 1 if core_mons else 3
    while len(linked) < minimum and sum(cards.values()) < 20:
        pivot = next((m for m in basics if used[m.name.casefold()] < 2),None)
        if pivot is None:
            return None
        cards[pivot.id] = cards.get(pivot.id,0)+1
        used[pivot.name.casefold()]+=1
        linked.append(pivot)
    mons = [get(cid)[0] for cid in cards if get(cid)[0].kind=='pokemon']
    while sum(cards.values()) < 20:
        scores = []
        for c in trainers:
            q = used[c.name.casefold()]
            priority = _trainer_weight(c,mons,energy,weights)
            if q >= 2 or priority is None:
                continue
            if c.effect in ('dawn_move_energy','elemental_switch') and len(linked)<2:
                continue
            # Search/draw are the rare effects where the second copy deserves
            # nearly as much as the first. Live under the supporter turn cap.
            penalty = 1 if c.effect in ('pokeball','research','rare_candy') else (3.5 if c.kind=='supporter' else 2.5)
            if c.kind == 'supporter':
                priority -= max(0,sum(n for cid,n in cards.items() if get(cid)[0].kind=='supporter')-6)
            scores.append((priority-q*penalty,c.id))
        if not scores:
            return None
        cid = min(scores,key=lambda x:(-x[0],x[1]))[1]
        cards[cid] = cards.get(cid,0)+1
        used[get(cid)[0].name.casefold()]+=1
    return cards if _structure(cards,energy,get,line,fixed) else None


def _opening_score(m, focal):
    breadth = (.43*m['damage_by_turn_2']+.22*m['damage_by_turn_3']+
               .19*m['bench_by_turn_2']+.16*m['attack_by_turn_2'])
    if not focal:
        return breadth
    return (.38*m['focus_play_by_turn_2'] + .20*m['focus_play_by_turn_3'] +
            .22*m['focus_attack_by_turn_3'] + .12*m['focus_snowy_by_turn_3'] + .08*breadth)


def _compatible_reference(rec, get, energy=None):
    if not isinstance(rec,Mapping) or not isinstance(rec.get('cards'),Mapping):
        return None
    if rec.get('simulation_blocked_reason') or rec.get('release_stage')=='catalog_only':
        return None
    try:
        cards = _shape(rec['cards'])
        zone = _energy_tuple(rec.get('energy_types'))
        if (sum(cards.values())!=20 or not _energy_valid(zone)
                or energy is not None and set(zone)!=set(energy)
                or not all(get(cid)[0] for cid in cards)
                or not _legal(cards,zone,get)):
            return None
        return cards
    except (ValueError, TypeError, RuleError):
        return None


def _screen(cards, energy, rivals, line, get, seed, *, order=None, games_per_rival=_SCREEN_GAMES, focus_ids=(), failure_details=None, paired=False, pilot_entry=None, allow_mirror=False):
    from batch_runner import run_technical_batch
    from deck_pilot import factories,describe
    if order is None:
        order = [cid for cid,n in sorted(cards.items()) for _ in range(n)]
    elif Counter(order) != dict(cards):
        raise ValueError('A ordem experimental não corresponde à lista.')
    deck = [get(cid)[0] for cid in order]
    # Compile once before sending a candidate to an isolated worker.
    if not allow_mirror and any(dict(cards)==dict(other) and set(energy)==set(zone) for _,other,zone in rivals):return None
    opponents=[(label,[get(cid)[0] for cid,n in sorted(other.items()) for _ in range(n)],zone) for label,other,zone in rivals]
    return _screen_compiled(deck,energy,opponents,line,seed,games_per_rival=games_per_rival,focus_ids=focus_ids,failure_details=failure_details,paired=paired,pilot_entry=pilot_entry)


def _screen_compiled(deck,energy,opponents,line,seed,*,games_per_rival,focus_ids=(),failure_details=None,paired=False,pilot_entry=None):
    from batch_runner import run_technical_batch
    from deck_pilot import factories,describe
    rows = []
    policy=describe(pilot_entry)
    policy_ids=[policy['left']['id'],policy['right']['id']] if 'left' in policy else [policy['id']]*2
    for index,(label,right,zone) in enumerate(opponents):
        report = run_technical_batch(deck,right,energy,zone,line_map=line,games=games_per_rival,
            seed=seed+100_000+index*1000,keep_replay=False,agent_mode='strategic',collect_details=False,diagnose=True,focus_ids=focus_ids,collect_outcomes=paired,agent_factories=factories(pilot_entry),policy_ids=policy_ids)
        if report['completed']!=games_per_rival or report['failed']:
            if failure_details is not None:
                failure_details.append(dict(rival=label,seed=report['seed'],completed=report['completed'],failed=report['failed'],not_attempted=report['not_attempted'],errors=report['errors'],completed_previous=sum(r['played'] for r in rows)))
            return None
        rows.append(dict(name=label,wins=report['outcomes']['left'],losses=report['outcomes']['right'],
                         draws=report['outcomes']['draw'],played=games_per_rival,
                         first_wins=report['first_player_splits']['left_first']['left'],
                         second_wins=report['first_player_splits']['right_first']['left'],
                         match_diagnostics=report.get('match_diagnostics'),pilot_counts=report.get('pilot_counts',{})))
        if paired:
            rows[-1].update(round_outcomes=report['round_outcomes'],round_seed=report['seed'],
                            round_offset=report['round_offset'],policy_ids=report['policy_ids'],
                            deck_signatures={s:d['signature'] for s,d in report['decks'].items()})
            if any(v.get('sequence_searches') for v in report.get('pilot_counts',{}).values()):
                rows[-1]['sequence_examples']={k:[n for n in notes if n.get('decision')=='sequence'][:8] for k,notes in report.get('pilot_examples',{}).items()}
    if not rows:return None
    games=games_per_rival*len(rows);wins=sum(r['wins'] for r in rows)
    return {'wins':wins,'games':games,'rate':wins/games,'rivals':rows,'games_per_rival':games_per_rival,'pilot_policy':describe(pilot_entry)}


def _swap_variants(cards, fixed, get, known):
    """Alter a single flexible copy in each relevant role, not pinned copies."""
    preferred = {}
    for c in sorted(known,key=lambda c:(c.id not in ('a2b-069','b1-225','a2-147','b3b-065'),c.id)):
        preferred.setdefault(c.effect,c)
    counts = _names(cards,get)
    stage_one = any(get(cid)[0].kind == 'pokemon' and get(cid)[0].stage == 1 for cid in cards)
    pairs = []
    for first,second in _SWAP_GROUPS:
        for a,b in ((first,second),(second,first)):
            if b not in preferred or b == 'elegant_cape' and not stage_one:
                continue
            new = preferred[b]
            if counts[new.name.casefold()] >= 2:
                continue
            donor = next((cid for cid,n in sorted(cards.items()) if n > fixed.get(cid,0)
                          and get(cid)[0].effect == a),None)
            if donor:
                pairs.append((donor,new.id))
                break
    sets = [(pair,) for pair in pairs]
    if len(pairs)==2:
        sets.append(tuple(pairs))
    baseline_order = [cid for cid,n in sorted(cards.items()) for _ in range(n)]
    for changes in sets:
        order = list(baseline_order)
        for donor,replacement in changes:
            order[order.index(donor)] = replacement
        variation = dict(Counter(order))
        if all(variation.get(cid,0)>=n for cid,n in fixed.items()):
            yield changes, variation, order


def _test_swaps(cards, baseline, fixed, get, known, energy, line, rivals, seed, focus_ids=(), pilot_entry=None):
    """Use real games against the same opponents/seeds, replacing exact slots."""
    chosen_cards, chosen_screen = cards,baseline
    rows = [{'changes':[], 'screen':baseline}]
    for changes, variation, order in _swap_variants(cards,fixed,get,known):
        if not _structure(variation,energy,get,line,fixed):
            continue
        try:
            screen = _screen(variation,energy,rivals,line,get,seed,order=order,focus_ids=focus_ids,pilot_entry=pilot_entry)
        except _HANDLERS:
            screen = None
        rows.append({'changes':[f'{get(a)[0].name} → {get(b)[0].name}' for a,b in changes],
                     'screen':screen})
        if (screen and screen['wins'] >= baseline['wins']+_SWAP_MARGIN_WINS
                and screen['wins'] > chosen_screen['wins']):
            chosen_cards,chosen_screen=variation,screen
    if len(rows)<=1:
        return cards,baseline,None
    return chosen_cards,chosen_screen,{'rows':rows,'changed':chosen_cards!=cards,
        'margin':_SWAP_MARGIN_WINS}


def completion_options(counts, energy_types, core, gameplay, *, candidate_decks=(),
                       screen_opponents=(), trials=128, seed=42, limit=3, focus_ids=None, objective="protagonist", allow_indirect=False, pilot_entry=None):
    """Add only; prioritize a working central line, then use real audited duels."""
    _check_trials(trials,seed)
    if type(limit) is not int or not 1 <= limit <= 3:
        raise ValueError('Selecione de 1 a 3 opções.')
    fixed = _shape(counts)
    energy = _energy_tuple(energy_types)
    catalog, raw = _indexes(core,gameplay)
    get = _compiler(catalog,raw)
    _,hard,static = _static(fixed,energy,get,catalog)
    if hard or static['cards_total']>=20:
        return []
    requested_mons = [get(cid)[0] for cid in sorted(fixed) if get(cid)[0].kind=='pokemon']
    # Evolved cards (when selected) are the default goal; otherwise a pinned
    # Eevee opening would count as "Glaceon is ready". Users can override it.
    has_evolution = any(c.stage > 0 for c in requested_mons)
    focus = tuple(c.id for c in requested_mons
                  if (not has_evolution or c.stage > 0)) if focus_ids is None else tuple(
                      c.id for c in requested_mons if c.id in focus_ids)
    if objective not in OBJECTIVES: raise ValueError("Objetivo inválido")
    if objective in ("protagonist","shared") and not allow_indirect and energy_review([c for c in requested_mons if c.id in focus],energy)["blocked"]:
        return []
    known = [c for cid in sorted(catalog) for c in [get(cid)[0]] if c]
    species = defaultdict(list)
    distinct = set()
    # Search alternative moves/abilities, not multiple indistinguishable arts.
    for c in sorted(known,key=lambda c:(-(_quality(c,energy)
                 + 3*(c.ability in ('boosted_evolution','quick_growth'))
                 + 2*any(a.effect=='search_eevee_evolution' for a in c.attacks)),c.id)):
        key = replace(c,id='')
        if key not in distinct:
            species[c.name.casefold()].append(c.id)
            distinct.add(key)
    line = evolution_line_map(list(raw.values()))
    trainers = [get(ids[0])[0] for ids in species.values() if get(ids[0])[0].effect in
                _COMMON.keys() | set().union(*(w.keys() for _,w in _MODES))]
    basics = [c for c in known if c.kind=='pokemon' and c.stage==0 and _can_pay(c,energy)
              and (c.element in (*energy,'colorless') or c.second_type in energy)
              and c.id == species[c.name.casefold()][0]]
    # Favor useful single-point starters with a meaningful attack, survivability
    # or a strong Water synergy, not free 10 damage as a goal in itself.
    basics.sort(key=lambda c:(-( _quality(c,energy)+ c.hp/30 + (1 if c.points==1 else 0)
                 + (3 if c.ability in ('legendary_pulse','space_rift','wash_out') else 0)
                 - (5 if c.hp<=40 else 0) ),c.id))
    import bench_strategy as bench
    donors = bench.sources(fixed, energy, get)
    candidates = {}
    def add(cards, name, origin, reference=False):
        if not cards or not _structure(cards,energy,get,line,fixed):
            return
        if not bench.valid(cards, fixed, energy, get, donors):
            return
        sig = tuple(sorted(cards.items()))
        if sig not in candidates:
            candidates[sig] = (cards,name,origin,reference)
    if donors:
        for cards, role in bench.partners(fixed, energy, get, donors, species, line, basics, trainers, _COMMON):
            add(cards, 'Ataque preparado no Banco', bench.reason(donors, role, get).rstrip('.'))
    refs = []
    for rec in _recipes(candidate_decks):
        template = _compatible_reference(rec,get,energy)
        if not template or not fixed:
            continue
        fit = _adapt_reference(fixed,template,get)
        if fit:
            refs.append((str(rec.get('name','Lista de referência')),fit))
    # Compare up to four actual compatible references, not random same-color lists.
    for title, cards in refs[:4]:
        add(cards,'Base da biblioteca',title,True)
        mons = [get(cid)[0] for cid in cards if get(cid)[0].kind=='pokemon']
        # Small coherent flex packages. Keep the Pokémon line intact; one
        # variant may instead replace its full Basic print with a legal one.
        for _,weights in _MODES:
            variant = dict(cards)
            pool = sorted(trainers,key=lambda c:(-(_trainer_weight(c,mons,energy,weights) or 0),c.id))
            for c in pool:
                target = _trainer_weight(c,mons,energy,weights)
                used = _names(variant,get)
                if c.effect in ('pokeball','research','misty','eevee_bag','irida','giant_cape') and target and used[c.name.casefold()]<2:
                    donors = []
                    for cid,n in variant.items():
                        old=get(cid)[0]
                        if n<=fixed.get(cid,0) or old.kind=='pokemon' or old.effect in ('fossil','rare_candy','pokeball','research',c.effect):
                            continue
                        level = _trainer_weight(old,mons,energy,weights) or 0
                        if target>=level+3:
                            donors.append((level,cid))
                    if donors:
                        _,cid = min(donors)
                        variant[cid]-=1
                        if not variant[cid]:
                            del variant[cid]
                        variant[c.id]=variant.get(c.id,0)+1
                        if sum(abs(variant.get(k,0)-cards.get(k,0)) for k in set(variant)|set(cards))>=6:
                            break
            add(variant,'Ajuste da referência',title,True)
    for i in range(12):
        title, weights = _MODES[i%len(_MODES)]
        add(_fill(fixed,energy,get,species,line,basics,trainers,weights,i),title,'Construída ao redor das escolhas')
        if i < 3:
            title, weights = _MODES[1]
            add(_fill(fixed,energy,get,species,line,basics,trainers,weights,i),title,
                'Construída ao redor das escolhas')
    preliminary=[]
    for cards,name,origin,reference in candidates.values():
        diag=_report(cards,energy,catalog,get,raw,min(trials,64),seed,line,focus)
        m=diag['metrics']
        if m.get('completed') and not m['failed']:
            preliminary.append((_opening_score(m,focus),reference,name,origin,cards))
    preliminary.sort(key=lambda x:(-x[0],not x[1],x[2],x[3],sorted(x[4].items())))
    pool=preliminary[:_SCREEN_CANDIDATES]
    # Always retain an actual reference for comparison if it is available.
    ref = next((row for row in preliminary if row[2]=='Base da biblioteca'),None)
    if ref and ref not in pool:
        pool[-1]=ref
    rivals=[]
    for rec in _recipes(screen_opponents)[:3]:
        ready = _compatible_reference(rec,get)
        if ready:
            rivals.append((str(rec.get('name','Adversário')),ready,_energy_tuple(rec.get('energy_types'))))
    tested=[]
    for _,reference,name,origin,cards in pool:
        try:
            screen = _screen(cards,energy,rivals,line,get,seed,focus_ids=focus,pilot_entry=pilot_entry) if rivals else None
        except _HANDLERS:
            screen = None
        # With a screen configured, a missing/incompatible result never
        # outranks a measured candidate.
        tested.append((screen,reference,name,origin,cards))
    # Refine opening estimates on only the five plausible finalists; validate
    # the displayed options with the user's exact count and seed.
    approx={tuple(sorted(row[4].items())):row[0] for row in pool}
    tested.sort(key=lambda x:(not objective_eligible(objective,x[0],focus),x[0] is None,-((x[0] or {}).get('rate',0)+objective_bonus(objective,x[0])),
                             -approx[tuple(sorted(x[4].items()))],not x[1],x[2]))
    results=[]
    swap_reviews = 0
    signatures = set()
    for screen,reference,name,origin,cards in tested[:max(limit,5)]:
        swaps = None
        if screen and swap_reviews < _SWAP_FINALISTS:
            cards,screen,swaps = _test_swaps(cards,screen,fixed,get,known,energy,line,rivals,seed,focus,pilot_entry=pilot_entry)
            if swaps:
                swap_reviews += 1
        signature = tuple(sorted(cards.items()))
        if signature in signatures:
            continue
        signatures.add(signature)
        diag=_report(cards,energy,catalog,get,raw,trials,seed,line,focus)
        m=diag['metrics']
        if not m.get('completed') or m['failed']:
            continue
        added={cid:n-fixed.get(cid,0) for cid,n in sorted(cards.items()) if n>fixed.get(cid,0)}
        name_focus = ', '.join(diag['focus_names'])
        text = f'{origin}. Preserva as cartas e a Zona escolhidas.'
        if name_focus:
            text += f' {name_focus} em jogo até o 3º turno: {m["focus_play_by_turn_3"]:.0%}.'
        roles = _describe_additions(cards, added, focus, get)
        if screen:
            worst = min(screen['rivals'],key=lambda r:r['wins']/r['played'])
            if worst['wins']/worst['played'] <= .25:
                diag['advice'].insert(0,f'Atenção contra {worst["name"]}: {worst["wins"]}/{worst["played"]} vitórias na triagem.')
            if screen['rate'] < .35:
                diag['advice'].insert(0,'Desempenho baixo contra os rivais deste teste. É uma hipótese, não uma lista recomendada para competir.')
            elif screen['rate'] < .50:
                diag['advice'].insert(0,'Perdeu mais da metade contra estes rivais. Confirme em uma série maior antes de adotar.')
        elif rivals:
            diag['advice'].insert(0,'Triagem comparável não concluída para esta lista. Não há evidência contra os rivais selecionados.')
        results.append(dict(name=name,cards=cards,added=added,energy_types=list(energy),diagnosis=diag,
                             score=_opening_score(m,focus),screen=screen,rationale=text,roles=roles,swaps=swaps,objective=objective,focus_summary=focus_summary(screen)))
    # A one-game gap in a small sample is not decisive; use the measured
    # central plan inside small win-rate bands, never the generic chip alone.
    results.sort(key=lambda x:(not objective_eligible(objective,x['screen'],focus),x['screen'] is None,
        -((x['screen']['rate']+objective_bonus(objective,x['screen'])) if x['screen'] else 0),-x['score'],
        -(x['screen']['wins'] if x['screen'] else 0),x['name']))
    output = results[:limit]
    repeated = Counter(o['name'] for o in output)
    for option in output:
        if repeated[option['name']]>1:
            starters = ', '.join(sorted({m.name for m in _basics(option['cards'],get)}))
            option['name'] += f' · {starters}' if starters else ''
    return output


def _describe_additions(cards, added, focus, get):
    focus_cards = [get(cid)[0] for cid in focus]
    roles = []
    for name in sorted({c.evolves_from for c in focus_cards if c.evolves_from}):
        matches = [(get(cid)[0],q) for cid,q in cards.items() if get(cid)[0].name.casefold()==name.casefold()]
        if matches:
            names = ', '.join(f'{q}× {c.name} {c.id.upper()}' for c,q in matches)
            roles.append(f'Linha central: {names} para evoluir o Pokémon em foco.')
    means = {
        'misty':'acelera Água quando acerta as moedas; não garante Energia',
        'eevee_bag':'reforça o ataque ou cura as evoluções de Eevee',
        'pokemon_communication':'troca um Pokémon da mão por outro aleatório do baralho',
        'rare_candy':'pula o Estágio 1 quando a linha evolutiva permite',
        'irida':'cura Pokémon com Energia de Água anexada',
        'red_supporter':'aumenta o dano contra o Ativo ex',
        'giant_cape':'dá +20 PS a qualquer Pokémon, inclusive Básicos',
        'elegant_cape':'dá +30 PS somente enquanto o Pokémon equipado for Estágio 1',
        'iono':'renova as duas mãos, mantendo a quantidade de cartas de cada jogador',
        'copycat':'renova sua mão usando o tamanho da mão adversária; pode render mais ou menos cartas',
    }
    for cid,q in sorted(added.items(),key=lambda pair:(-pair[1],pair[0])):
        c=get(cid)[0]
        if c.effect in means:
            roles.append(f'{q}× {c.name}: {means[c.effect]}.')
    return roles[:5]


def validate_option_against(option, opponent, core, gameplay, *, games=16, seed=42, pilot_entry=None):
    """Optional audited games against an explicit comparator; never auto-select a rival."""
    _check_trials(games,seed,MAX_FINALIST_GAMES)
    from deck_pilot import factories
    from batch_runner import run_technical_batch
    catalog,raw=_indexes(core,gameplay)
    get=_compiler(catalog,raw)
    left_e=_energy_tuple(option.get('energy_types'))
    right_e=_energy_tuple(opponent.get('energy_types'))
    left, hard_left, _=_static(_shape(option.get('cards')),left_e,get,catalog)
    right, hard_right, _=_static(_shape(opponent.get('cards')),right_e,get,catalog)
    if hard_left or hard_right or len(left)!=20 or len(right)!=20:
        raise ValueError('O ensaio contra um adversário exige duas listas completas e suportadas: '
                         + ' '.join(hard_left+hard_right))
    return run_technical_batch(left,right,left_e,right_e,games=games,seed=seed,keep_replay=False,
        line_map=evolution_line_map(list(raw.values())),agent_mode='strategic',
        collect_details=False,left_payload=option,right_payload=opponent,diagnose=True,
        focus_ids=(option.get('diagnosis') or {}).get('focus_ids',()),agent_factories=factories(pilot_entry))


def compare_energy_zones(option, core, gameplay, *, opponents, priority=None, games=64, seed=42, pilot_entry=None):
    """Compare the unchanged list across a bounded set of direct-cost zones.
    Exploratory, not a guarantee of optimal multicolor scheduling.
    """
    _check_trials(games,seed,512)
    catalog,raw=_indexes(core,gameplay); get=_compiler(catalog,raw)
    cards=_shape(option['cards']); zone=_energy_tuple(option['energy_types'])
    focus=tuple(option.get('diagnosis',{}).get('focus_ids',()))
    deck,hard,_=_static(cards,zone,get,catalog)
    if hard or len(deck)!=20: raise ValueError('A comparação requer 20 cartas suportadas.')
    mons=[c for c in deck if c.kind=='pokemon']
    focal=[c for c in mons if c.id in focus]
    if not focal: focal=mons
    zones=[zone]
    for group in (mons,focal):
        review=energy_review(group,zone)
        candidate=tuple(review['suggested'])
        if candidate and all(set(candidate)!=set(z) for z in zones): zones.append(candidate)
    # Try an extra type only if it enables a currently uncovered attack cost.
    for c in mons:
        for a in c.attacks:
            extra=set(a.cost)-{'colorless',*zone}
            candidate=tuple(sorted(set(zone)|extra))
            if extra and _energy_valid(candidate) and all(set(candidate)!=set(z) for z in zones): zones.append(candidate)
    zones=zones[:4]
    line=evolution_line_map(list(raw.values())); rivals=[]
    for entry in opponents:
        ready=_compatible_reference(entry,get)
        if ready and len(rivals)<3: rivals.append((str(entry.get('name','Adversário')),ready,_energy_tuple(entry.get('energy_types'))))
    rows=[]
    for z in zones:
        report=_screen(cards,z,rivals,line,get,seed,games_per_rival=games,focus_ids=focus,pilot_entry=pilot_entry)
        rows.append({'energy_types':list(z),'screen':report,'focus':focus_summary(report),'direct':energy_review(focal,z)})
    return {'seed':seed,'games_per_rival':games,'rows':rows,'priority':priority,'cards':cards}
