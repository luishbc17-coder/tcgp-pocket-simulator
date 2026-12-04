"""Exact-ID deck composition and bounded technical opening scenarios.

Recommendations add cards only; opening simulations use the actual simulator
and a passive target, not a substitute for PvP or a metagame model.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping

from battle_engine import Attack, Battle, Card, RuleAgent, RuleError, UnsupportedEffect, validate_deck
from gameplay_catalog import compile_card, evolution_line_map
from matchup_compatibility import VALID_ENERGIES

MAX_OPENING_TRIALS = 512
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
    ('Abertura consistente', {'pokeball': 5, 'research': 4, 'pokemon_communication': 3, 'rare_candy': 4}),
    ('Ataque cedo', {'pokeball': 4, 'research': 2, 'dawn_move_energy': 3, 'leaf': 2, 'switch': 2}),
    ('Plano com reserva', {'pokeball': 4, 'research': 3, 'potion': 2, 'leaf': 3, 'x_speed': 2}),
)
_BASES = ('pa-005','pa-007','pa-001','pa-002','a2-150','a2-146','a3-144','c1-127')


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
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.first_attack = self.first_damage = None
        self.reserve_turn = 0 if self.players[0].bench else None
        self.one_basic = not self.players[0].bench

    def end_turn(self):
        if self.current == 0 and self.players[0].bench and self.reserve_turn is None:
            self.reserve_turn = self.players[0].turns_taken
        return super().end_turn()

    def _damage_target(self, victim, pokemon, amount, scorer, source, attack_damage=False, *, ability_damage=False):
        before = pokemon.damage if pokemon else 0
        res = super()._damage_target(victim,pokemon,amount,scorer,source,attack_damage,
                                     ability_damage=ability_damage)
        if (victim == 1 and scorer == 0 and self.current == 0 and pokemon
                and pokemon.damage > before and self.first_damage is None):
            self.first_damage = self.players[0].turns_taken
        return res

    def attack(self, *args, **kwargs):
        own_turn = self.players[0].turns_taken if self.current == 0 else None
        before = sum(m.damage for m in self.players[1].all_in_play())
        points = self.players[0].points
        res = super().attack(*args, **kwargs)
        if own_turn is not None:
            if self.first_attack is None:
                self.first_attack = own_turn
            after = sum(m.damage for m in self.players[1].all_in_play())
            if self.first_damage is None and (after > before or self.players[0].points > points):
                self.first_damage = own_turn
        return res


def _opening_one(deck, energy, line_map, seed, first):
    game = _OpeningBattle(deck, list(_TRAINING_DECK), energy, ('water',),
                          seed=seed, force_first=0 if first else 1)
    policy = RuleAgent(line_map)
    while not game.finished and game.players[0].turns_taken < 3:
        if game.current == 1:
            game.begin_turn()
            game.end_turn()
        else:
            policy.play_turn(game)
    return game.one_basic, game.reserve_turn, game.first_attack, game.first_damage


def _observed(rows):
    n = len(rows)
    def rate(check):
        return sum(check(*row) for row in rows)/n if n else None
    d = {'completed':n,'opening_only_one_basic':rate(lambda lone,*_:lone),
         'bench_by_turn_2':rate(lambda _,bench,*rest: bench is not None and bench <= 2)}
    for t in range(1,4):
        d[f'attack_by_turn_{t}'] = rate(lambda _,__,attack,___:attack is not None and attack<=t)
        d[f'damage_by_turn_{t}'] = rate(lambda _,__,___,hit:hit is not None and hit<=t)
    return d


def _scenarios(deck, energy, line_map, trials, seed):
    # Match seed and first/second schedule across options; input insertion order
    # cannot influence the random order (deck is sorted by exact ID upstream).
    sides = {True:[],False:[]}
    errors = []
    for i in range(trials):
        first = i % 2 == 0
        try:
            sides[first].append(_opening_one(deck,energy,line_map,seed+i,first))
        except _HANDLERS as e:
            if len(errors) < 5:
                errors.append(f'Semente {seed+i} ({"primeiro" if first else "segundo"}): {e}')
    result = _observed(sides[True]+sides[False])
    result.update(trials=trials, failed=trials-result['completed'], seed=seed, errors=errors,
                  first=_observed(sides[True]), second=_observed(sides[False]))
    return result


def _report(counts, energy, catalog, get, raw, trials, seed, line_map=None):
    deck,hard,report = _static(counts,energy,get,catalog)
    report['energy_types']=list(energy)
    if report['cards_total'] != 20 or hard:
        return report
    try:
        validate_deck(deck,energy)
    except RuleError as e:
        report['issues'].append(f'Verificação estrutural do motor: {e}')
        return report
    if line_map is None:
        line_map = evolution_line_map(list(raw.values()))
    m = report['metrics'] = _scenarios(deck,energy,line_map,trials,seed)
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
    if not advice:
        advice.append('Não apareceu um gargalo claro nestas aberturas. Teste a lista contra adversários específicos para medir pressão e recuperação.')
    return report


def composition_report(counts, energy_types, core, gameplay, *, trials=256, seed=42):
    """Inspect even a partial recipe; never synthesize gameplay for unsupported IDs."""
    _check_trials(trials,seed)
    cards = _shape(counts)
    catalog, raw = _indexes(core,gameplay)
    return _report(cards,_energy_tuple(energy_types),catalog,_compiler(catalog,raw),raw,trials,seed)


def _quality(card, energy):
    own = [a for a in card.attacks if all(t == 'colorless' or t in energy for t in a.cost)]
    if not own:
        return -8 if card.kind=='pokemon' else 0
    return max((min(160,a.damage)/16 - 2.4*len(a.cost) for a in own),default=-8) + min(150,card.hp)/100


def _names(counts, get):
    return Counter({name:sum(n for cid,n in counts.items() if get(cid)[0].name.casefold()==name)
                    for name in {get(cid)[0].name.casefold() for cid in counts}})


def _finish(fixed, template, general, mode, preferred, get, energy, species, line_map):
    cards = dict(fixed)
    usage = _names(cards,get)
    basics = sum(n for cid,n in cards.items() if get(cid)[0].kind=='pokemon' and get(cid)[0].stage==0)
    useful_kinds = {'pokemon','item','supporter','tool','stadium'}
    while sum(cards.values()) < 20:
        steps = sum(cards.values())
        left = 20-steps
        evolves_from = {c.evolves_from.casefold() for cid in cards
                        for c in [get(cid)[0]] if c.kind=='pokemon' and c.stage>0 and c.evolves_from}
        want = set(evolves_from)
        # If an evolution is already pinned, look backwards through its
        # actual exact-name predecessor line before suggesting unrelated cards.
        for child in tuple(evolves_from):
            pred = line_map.get(child)
            if pred:
                want.add(pred.casefold())
        pool=set(template) | set(general)
        for name in want:
            pool.update(species.get(name,())[:6])
        ranked=[]
        for cid in pool:
            c,_ = get(cid)
            if not c or c.kind not in useful_kinds or c.effect == 'fossil':
                # Add a Fossil only if the user or named template needs it.
                if not c or c.name.casefold() not in want and cid not in template:
                    continue
            name=c.name.casefold()
            if cards.get(cid,0)>=2 or usage[name]>=2:
                continue
            is_basic=c.kind=='pokemon' and c.stage==0
            if left==1 and not basics and not is_basic:
                continue
            if c.kind=='pokemon' and c.stage>0 and name not in want and cid not in template:
                continue
            score = 0.0
            if cid in template and cards.get(cid,0)<template[cid]:
                score += 7
            if name in want and usage[name]==0:
                score += 14
            if c.evolves_from and usage[c.evolves_from.casefold()] and name not in usage:
                score += 4
            if c.kind=='pokemon':
                score += _quality(c,energy)
            if is_basic:
                score += max(0,5-basics)*1.5
                if not basics:
                    score += 25
                if preferred == 1:
                    score += 1.5
            score += mode.get(c.effect,0)
            if c.kind != 'pokemon' and usage[name]:
                score -= 2
            if c.kind == 'pokemon' and cid not in template and name not in want and basics >= 5:
                score -= (4 if preferred==1 else 8)
            ranked.append((score,cid))
        if not ranked:
            return None
        _,cid=min(ranked,key=lambda item:(-item[0],item[1]))
        c=get(cid)[0]
        cards[cid]=cards.get(cid,0)+1
        usage[c.name.casefold()]+=1
        if c.kind=='pokemon' and c.stage==0:
            basics+=1
    try:
        validate_deck([get(cid)[0] for cid,n in cards.items() for _ in range(n)], energy)
    except RuleError:
        return None
    return cards


def _recipes(candidate_decks):
    if isinstance(candidate_decks, Mapping):
        if 'cards' in candidate_decks:
            return [candidate_decks]
        return list(candidate_decks.values())
    return list(candidate_decks or ())


def completion_options(counts, energy_types, core, gameplay, *, candidate_decks=(),
                       trials=128, seed=42, limit=3):
    """Return up to three exact-ID, add-only legal 20-card technical candidates."""
    _check_trials(trials,seed)
    if type(limit) is not int or not 1 <= limit <= 3:
        raise ValueError('Selecione de 1 a 3 opções.')
    fixed = _shape(counts)
    energy = _energy_tuple(energy_types)
    catalog, raw=_indexes(core,gameplay)
    get = _compiler(catalog,raw)
    _,hard,static = _static(fixed,energy,get,catalog)
    if hard or static['cards_total']>=20:
        return []
    known = [c for cid in sorted(catalog) for c in [get(cid)[0]] if c]
    if not any(c.kind=='pokemon' and c.stage==0 for c in known):
        return []
    species=defaultdict(list)
    for c in sorted(known,key=lambda c:(-_quality(c,energy),c.id)):
        species[c.name.casefold()].append(c.id)
    line=evolution_line_map(list(raw.values()))
    fixed_names = _names(fixed,get)
    opts=[]
    for rec in _recipes(candidate_decks):
        if not isinstance(rec,Mapping) or not isinstance(rec.get('cards'),Mapping):
            continue
        template={cid:n for cid,n in rec['cards'].items()
                  if isinstance(cid,str) and type(n) is int and 1<=n<=2 and get(cid)[0]}
        overlap=sum(min(n,template.get(cid,0)) for cid,n in fixed.items())
        family=sum(get(cid)[0].name.casefold() in fixed_names for cid in template)
        if template:
            same = set(rec.get('energy_types') or ())==set(energy)
            opts.append((3*overlap+family+4*same,str(rec.get('name','Lista de referência')),template))
    opts.sort(key=lambda x:(-x[0],x[1],sorted(x[2].items())))
    # Use a small and transparent fallback pool plus archetype recipes. To avoid
    # flooding candidates with alternate art, take one best exact ID per name
    # here; a user-picked ID and template prints remain untouched.
    baseline = [cid for cid in _BASES if get(cid)[0]]
    unique_basic = [grp[0] for name,grp in species.items()
                    if get(grp[0])[0].kind=='pokemon' and get(grp[0])[0].stage==0]
    ranked_basic = sorted(unique_basic,key=lambda cid:(-_quality(get(cid)[0],energy),cid))
    for card in known:
        if card.kind=='pokemon' or card.id in baseline or card.effect == 'fossil':
            continue
        if card.effect in ('pokeball','research','pokemon_communication','rare_candy','potion','x_speed','leaf','switch','field_blower'):
            if card.id == species[card.name.casefold()][0]:
                baseline.append(card.id)
    general = list(dict.fromkeys(baseline+ranked_basic[:24]))
    evaluated = []
    seen = set()
    selected_templates = opts[:3]
    templates = [('Ajuste de composição', {})]
    templates.extend((name,deck) for _,name,deck in selected_templates)
    for origin,template in templates:
        for i,(name, weights) in enumerate(_MODES):
            drafted=_finish(fixed,template,general,weights,i,get,energy,species,line)
            if not drafted:
                continue
            sig=tuple(sorted(drafted.items()))
            if sig in seen:
                continue
            seen.add(sig)
            additions={cid:n-fixed.get(cid,0) for cid,n in sorted(drafted.items()) if n>fixed.get(cid,0)}
            diagnosis=_report(drafted,energy,catalog,get,raw,min(trials,32),seed,line)
            m=diagnosis['metrics']
            if not m.get('completed') or m['failed']:
                continue
            score=_opening_score(m)
            evaluated.append((score,name,origin,drafted,additions,diagnosis))
    results = []
    remaining=sorted(evaluated,key=lambda item:(-item[0],item[1],item[2],sorted(item[3].items())))
    selected=[]
    while remaining and len(selected)<limit:
        # Prefer recipe diversity only among similar-quality options.
        def ranked(item):
            option_set=set(item[4])
            overlap=max((len(option_set & set(prev[4]))/len(option_set | set(prev[4]))
                         for prev in selected),default=0)
            return item[0]-.08*overlap
        selected.append(remaining.pop(max(range(len(remaining)),key=lambda j:ranked(remaining[j]))))
    for _,name,origin,drafted,added,_ in selected:
        diagnosis=_report(drafted,energy,catalog,get,raw,trials,seed,line)
        m=diagnosis['metrics']
        if not m.get('completed') or m['failed']:
            continue
        results.append({'name':name,'cards':drafted,'added':added,'energy_types':list(energy),
            'diagnosis':diagnosis,'score':_opening_score(m),
            'rationale':f'{origin}. Preserva as cartas e a Zona escolhidas. '
                        f'{m["damage_by_turn_2"]:.0%} causaram dano e {m["bench_by_turn_2"]:.0%} '
                        'baixaram uma reserva até o segundo turno no ensaio sem pressão.'})
    results.sort(key=lambda item:-item['score'])
    repeated=Counter(option['name'] for option in results)
    for index, option in enumerate(results,1):
        if repeated[option['name']] > 1:
            option['name'] = f'{option["name"]} ({index})'
    return results


def _opening_score(m):
    return .43*m['damage_by_turn_2']+.22*m['damage_by_turn_3']+.19*m['bench_by_turn_2']+.16*m['attack_by_turn_2']


def validate_option_against(option, opponent, core, gameplay, *, games=16, seed=42):
    """Optional audited games against an explicit comparator; never auto-select a rival."""
    _check_trials(games,seed,MAX_FINALIST_GAMES)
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
        collect_details=False,left_payload=option,right_payload=opponent)
