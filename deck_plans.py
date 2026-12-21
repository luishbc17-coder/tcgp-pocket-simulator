"""Generate distinct, bounded game plans around the user's unchanged draft."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import replace

from battle_engine import RuleAgent
import bench_strategy as bench
import builder_links
from gameplay_catalog import evolution_line_map
from strategic_cards import profile
from deck_objectives import energy_review, objective_bonus, OBJECTIVES, focus_summary, objective_eligible
from deck_lab import (
    _COMMON, _HANDLERS, _OpeningBattle, _TRAINING_DECK, _can_pay, _check_trials,
    _compatible_reference, _compiler, _describe_additions, _energy_tuple, _fill,
    _indexes, _line_requirements, _quality, _report, _screen, _shape, _static, _structure,
)

PLAN_NAMES = {
    'consistency': 'Consistência da linha principal',
    'tempo': 'Tempo com atacante secundário',
    'energy': 'Aceleração de Energia',
}
_PLAN_SAMPLE = 48
_MATCHUP_SAMPLE = 48
_MATCHUP_SHORTLIST = 12
_ATTACK_GIFTS = {
    'zone_water_to_two_bench', 'zone_psychic_to_two_bench', 'psy_turbo_one_psychic',
    'energizer_wheel', 'fantasia_force', *bench.GIFTS,
}
_ENERGY_ABILITIES = {
    'ice_maker', 'electrocreation', 'aqua_charge', 'thunderclap_flash',
    'legendary_drive', 'flame_aura', 'roar_in_unison', 'volt_charge',
}
_ENERGY_TRAINERS = {'misty', 'electric_generator', 'wally', 'professor_sada', 'flame_patch'}

# Trainer priorities for an Eevee-based Water line. The Pokémon roles are
# supplied independently; these are candidate packages, not a hard-coded winner.
_WATER_PACKAGES = (
    ('a2-146','b3b-065','b3b-065','a2a-072','a2a-072','a2-150','pa-002'),
    ('a2-146','b2-147','b2-147','b3b-065','b3-147','a2-150','a2a-072'),
    ('a2-146','a2-147','b2-145','b2-145','a2a-072','a2-150','pa-002'),
    ('a2-146','b3b-065','b2-145','b2-145','a2a-072','a2-150','pa-002'),
    ('a2-146','b2-145','b2-145','a2a-072','a2a-072','a2-150','pa-002'),
    ('a2-146','a2-146','b2-150','b2-145','b3b-065','a2-150','a2a-072'),
    ('a2-146','b2-147','b2-147','a2a-072','a2a-072','b2-145','a2-150'),
)


def _ready_hit(card, energy):
    return max((max(a.damage, 40 if a.effect == 'both_benches_times_20' else 0)
                for a in card.attacks if len(a.cost)<=2 and set(a.cost)<={*energy,'colorless'}),default=0)


def _model_role(deck, energy, line, seed, first, role_ids, energy_targets, destination_types, sources):
    """Record only actual effects; moving existing Energy is not acceleration."""
    class PlanBattle(_OpeningBattle):
        extra_turn = None
        def _zone_attach(self, i, target, kind, source):
            super()._zone_attach(i,target,kind,source)
            if (i == 0 and source != 'manual energy' and self.extra_turn is None
                    and (target.card.id in energy_targets or target.card.name.casefold() in energy_targets)
                    and kind in destination_types and (not sources or source in sources
                                                         or source.split(' — ',1)[0] in sources)):
                self.extra_turn = self.players[0].turns_taken
    game = PlanBattle(deck,list(_TRAINING_DECK),energy,('water',),seed=seed,
                      force_first=0 if first else 1,focus=role_ids)
    policy = RuleAgent(line)
    while not game.finished and game.players[0].turns_taken < 3:
        if game.current == 1:
            game.begin_turn()
            game.end_turn()
        else:
            policy.play_turn(game)
    return (game.focus_damage is not None and game.focus_damage <= 2,
            game.focus_damage is not None and game.focus_damage <= 3,
            game.extra_turn is not None and game.extra_turn <= 2,
            game.extra_turn is not None and game.extra_turn <= 3,
            game.focus_play is not None and game.focus_play <= 2,
            game.focus_play is not None and game.focus_play <= 3,
            game.focus_attack is not None and game.focus_attack <= 3)


def _evidence(cards, energy, line, focus, secondary, key, get, seed, samples):
    deck = [get(cid)[0] for cid,n in sorted(cards.items()) for _ in range(n)]
    tracked = secondary if key=='tempo' else focus
    focus_counts = {cid:cards[cid] for cid in focus}
    targets = {*focus, *_line_requirements(focus_counts,get,line)}
    cost_types = {e for cid in focus for a in get(cid)[0].attacks for e in a.cost}
    if 'colorless' in cost_types:
        cost_types.update(energy)
    sources = set()
    if key=='energy':
        abilities={
            'ice_maker':'Baxcalibur — Ice Maker', 'electrocreation':'Electrocreation',
            'aqua_charge':'Aqua Charge', 'thunderclap_flash':'Thunderclap Flash',
            'roar_in_unison':'Hydreigon — Roar in Unison', 'volt_charge':'Magneton — Volt Charge',
        }
        for cid in secondary:
            c=get(cid)[0]
            if c.kind!='pokemon':
                sources.add(c.name)
            sources.update(a.name for a in c.attacks if a.effect in _ATTACK_GIFTS)
            if c.ability in abilities:
                sources.add(abilities[c.ability])
        if not sources:
            return dict(damage2=0,damage3=0,extra2=0,extra3=0,in_play2=0,in_play3=0,attack3=0,valid=0,failed=0)
    rows,failed=[],0
    for i in range(samples):
        try:
            rows.append(_model_role(deck,energy,line,seed+i,i%2==0,tracked,targets,cost_types,sources))
        except _HANDLERS:
            failed+=1
    keys=('damage2','damage3','extra2','extra3','in_play2','in_play3','attack3')
    return {**{k:sum(r[j] for r in rows)/len(rows) if rows else 0 for j,k in enumerate(keys)},
            'valid':len(rows),'failed':failed}


def _role_score(key, e):
    if key=='tempo':
        return .70*e['damage2']+.30*e['damage3']
    if key=='energy':
        return .6*e['extra2']+.23*e['extra3']+.17*e['attack3']
    return .52*e['in_play2']+.28*e['in_play3']+.20*e['attack3']


def _matchup_rank(screen, role, priority):
    if not screen:
        return role
    targets = [row for row in screen['rivals'] if row['name']==priority]
    if not targets:
        return .50*screen['rate']+.50*role
    match=targets[0]
    # Favor both total wins and holding up when starting. This is an explicit
    # tradeoff, not an estimate of real-world metagame win probability.
    first=2*match['first_wins']/match['played']
    return .57*match['wins']/match['played']+.23*first+.12*screen['rate']+.08*role


def _forced(pinned, cards, get, energy):
    requested=dict(pinned)
    for cid,n in cards.items():
        if not get(cid)[0]:
            return None
        requested[cid]=max(requested.get(cid,0),n)
    if sum(requested.values())>20:
        return None
    names=defaultdict(int)
    for cid,n in requested.items():
        names[get(cid)[0].name.casefold()]+=n
    return requested if max(names.values(),default=0)<=2 else None


def _water_seeds(fixed, key, get, energy, focus):
    if set(energy)!={'water'} or not any(get(cid)[0].ability=='snowy_terrain' for cid in focus):
        return
    roles={
        'consistency': [({},())],
        'tempo': [({cid:1},(cid,)) for cid in ('a4a-020','b2a-037','b4-048','a2-047')],
        'energy': [({'a2-050':1},('a2-050',)),
                   ({'a2-050':1,'a4a-020':1},('a2-050',)),
                   ({'a2-050':1,'b2a-037':1},('a2-050',)),
                   ({'a1a-019':1},('a1-220',))],
    }
    for added,role in roles[key]:
        for eevee in ('c1-107','a3b-055','b1-184'):
            for pack in _WATER_PACKAGES:
                base = _forced(fixed,{eevee:2,**added},get,energy)
                if base is None:
                    continue
                # Seed curated support; each list still gets scored on engine
                # outcomes and retains all already chosen cards verbatim.
                from collections import Counter
                slots = Counter(('pa-005','pa-005','pa-007','pa-007','a3b-066','a3b-066',
                                 'a1-220','a1-220','b1-225',*pack))
                draft=dict(base)
                for cid,n in slots.items():
                    if not get(cid)[0]:
                        continue
                    while draft.get(cid,0)<n and sum(draft.values())<20:
                        name=get(cid)[0].name.casefold()
                        if sum(q for k,q in draft.items() if get(k)[0].name.casefold()==name)>=2:
                            break
                        draft[cid]=draft.get(cid,0)+1
                yield draft,role


def distinct_core(left, right, get):
    """Require a different Pokémon and at least three changed slots, ignoring artwork."""
    from collections import Counter
    def profile_of(cards):
        counts, pokemon = Counter(), set()
        for cid, n in cards.items():
            card = get(cid)[0]
            counts[card.name] += n
            if card.kind == 'pokemon':
                pokemon.add(card.name)
        return counts, pokemon
    a, first = profile_of(left)
    b, second = profile_of(right)
    return first != second and sum((a - b).values()) >= 3


BUILD_PROFILES = ('Competitivo', 'Alternativo', 'Contra-meta')


def select_finalist(finals, order, get, style):
    leader = max(finals, key=order)
    if style != 'Alternativo' or not leader[6]:
        return leader, False
    # Compare only final games within the same plan and eligibility tier.
    challengers = [r for r in finals if r[6] and order(r)[0] == order(leader)[0]
                   and r[6]['rate'] + .10 + 1e-12 >= leader[6]['rate']
                   and distinct_core(r[4], leader[4], get)]
    return (max(challengers, key=order), True) if challengers else (leader, False)


def role_plan_options(counts, energy_types, core, gameplay, *, screen_opponents=(),
                      priority=None,trials=256,seed=42,focus_ids=None,objective="protagonist",allow_indirect=False,pilot_entry=None,
                      search_mode="Completo",workers=1,search_state=None,progress=None,publish=None,seconds=None,deck_memory=None,discover=False,style='Competitivo'):
    """Return at most one measured candidate per plan, never substitute a decoy."""
    from deck_search import MODES,SearchRunner,joint_packages
    opening_sample,first_games,finalists_n,final_games=MODES[search_mode]
    if style not in BUILD_PROFILES:
        raise ValueError('Perfil de montagem inválido.')
    if style == 'Contra-meta':
        if not priority:
            raise ValueError('Escolha o adversário do Contra-meta.')
        screen_opponents = [d for d in screen_opponents if d.get('name') == priority][:1]
        first_games *= 3
        final_games *= 3
    _check_trials(trials,seed)
    fixed=_shape(counts)
    energy=_energy_tuple(energy_types)
    catalog,raw=_indexes(core,gameplay)
    get=_compiler(catalog,raw)
    _,hard,status=_static(fixed,energy,get,catalog)
    if hard or status['cards_total']>=20:
        return []
    selected=[get(cid)[0] for cid in fixed if get(cid)[0].kind=='pokemon']
    if not selected:
        return []
    if focus_ids is None:
        derived=[c for c in selected if c.stage>0]
        focused=derived or selected
    else:
        focused=[c for c in selected if c.id in focus_ids] or selected
    focus=tuple(c.id for c in focused)
    if objective not in OBJECTIVES: raise ValueError("Objetivo inválido")
    if objective in ("protagonist","shared") and not allow_indirect and energy_review(focused,energy)["blocked"]:
        return []
    line=evolution_line_map(list(raw.values()))
    linked=set(_line_requirements({cid:fixed[cid] for cid in focus},get,line))
    linked.update(c.name.casefold() for c in focused)
    known=[c for cid in sorted(catalog) for c in [get(cid)[0]] if c]
    species=defaultdict(list)
    seen=set()
    for c in sorted(known,key=lambda c:(-(_quality(c,energy)+3*(c.ability=='boosted_evolution')
            +2*any(a.effect=='search_eevee_evolution' for a in c.attacks)),c.id)):
        key=replace(c,id='')
        if key not in seen:
            seen.add(key)
            species[c.name.casefold()].append(c.id)
    basics=[get(ids[0])[0] for ids in species.values()
            if get(ids[0])[0].kind=='pokemon' and get(ids[0])[0].stage==0 and _can_pay(get(ids[0])[0],energy)]
    basics.sort(key=lambda c:(-(_ready_hit(c,energy)+c.hp/10-1.5*c.retreat+14*(c.ability=='legendary_pulse')),c.id))
    trainers=[get(ids[0])[0] for ids in species.values() if get(ids[0])[0].kind in ('item','tool','supporter','stadium')]
    rivals=[]
    for entry in screen_opponents:
        ready=_compatible_reference(entry,get)
        if ready and len(rivals)<3:
            rivals.append((str(entry.get('name','Adversário')),ready,_energy_tuple(entry.get('energy_types'))))
    if style == 'Contra-meta' and not rivals:
        raise ValueError('O adversário escolhido não está disponível para simulação. Escolha outro.')
    common={**_COMMON,'copycat':6.,'may':5.,'sightseer':5.,'protective_poncho':3.,
            'elegant_cape':4.,'lucky_ice_pop':5.,'center_lady':4.}
    weights={
        'consistency': {**common,'research':13,'pokeball':12,'pokemon_communication':10,'rare_candy':13},
        'tempo': {**common,'research':13,'pokeball':12,'rare_candy':12,'x_speed':7,'leaf':6,'lucky_ice_pop':8},
        'energy': {**common,'research':12,'pokeball':12,'rare_candy':12,'misty':11,'electric_generator':10},
    }
    donors = bench.sources(fixed, energy, get)

    used_roles = set()
    reserved=set()
    options=[]
    with SearchRunner(energy,rivals,line,get,focus,pilot_entry,workers=workers,state=search_state,progress=progress,seconds=seconds) as runner:
        opening_cache=runner.state.setdefault('opening',{})
        def evidence_for(cards,role,key,samples):
            sig=(runner.namespace,('bench-v1',donors,key) if donors else key,tuple(sorted(cards.items())),tuple(role),seed,samples)
            if sig not in opening_cache:
                runner.check()
                if donors:
                    # Measure energy from the opener to the finisher or its pre-evolution.
                    result = _evidence(cards,energy,line,role,donors,'energy',get,seed,samples)
                    opening_cache[sig] = result
                else:
                    opening_cache[sig]=_evidence(cards,energy,line,focus,role,key,get,seed,samples)
                runner.work_done+=1
            return opening_cache[sig]
        for key,title in PLAN_NAMES.items():
            if progress:progress(title+" · aberturas",0,1,runner.games,runner.reused)
            raw_candidates=[]
            themed=[] if donors or discover else list(_water_seeds(fixed,key,get,energy,focus))
            raw_candidates.extend(themed)
            support = []
            if donors:
                raw_candidates = list(bench.partners(fixed, energy, get, donors, species,
                                                      line, basics, trainers, weights[key]))
                if discover:
                    for base, role in raw_candidates[:5]:
                        team = [get(cid)[0] for cid in base if get(cid)[0].kind == 'pokemon']
                        targeted = builder_links.weights_for(team, energy, weights[key])
                        pins = {cid:n for cid,n in base.items() if get(cid)[0].kind == 'pokemon'}
                        pins.update({cid:n for cid,n in fixed.items() if cid not in pins})
                        pool = [c for c in trainers if c.effect not in ('misty','pokemon_communication')]
                        variant = _fill(pins,energy,get,species,line,basics,pool,targeted,0)
                        if variant:
                            raw_candidates.append((variant,role))
            elif key=='consistency':
                support=[({},())]
            elif key=='tempo':
                alts=[c for c in basics if c.name.casefold() not in linked and _ready_hit(c,energy)>=25]
                if discover:
                    alts = [c for c in alts if _ready_hit(c,energy)>=60 or c.ability]
                support=[({c.id:1},(c.id,)) for c in alts[:12]]
            else:
                gifts=[c for c in known if c.kind=='pokemon' and c.name.casefold() not in linked
                       and 'energy_team' in profile(c,energy,focused,focused)['roles']]
                dedup={}
                for c in sorted(gifts,key=lambda c:(c.stage,-c.hp,c.id)):
                    dedup.setdefault(c.name.casefold(),c)
                # Generic support is considered even when a themed seed exists.
                support=[({c.id:1},(c.id,)) for c in list(dedup.values())[:8]]
                for c in trainers:
                    if 'energy_team' in profile(c,energy,focused,focused)['roles'] and c.effect in ('misty','electric_generator'):
                        if not any(c.id in p for p,_ in support): support.append(({c.id:2},(c.id,)))
                intrinsic=tuple(c.id for c in focused if 'energy_self' in profile(c,energy,focused,focused)['roles'])
                if intrinsic: support.append(({},intrinsic))
            if discover and not donors and key=='tempo':
                # Include evolved attackers rather than limiting the pool to Basics.
                evolved = [c for c in known if c.kind=='pokemon' and c.stage==1
                           and c.name.casefold() not in linked and _ready_hit(c,energy)>=60]
                evolved.sort(key=lambda c:(-_ready_hit(c,energy),-c.hp,c.id))
                for c in list({c.name:c for c in evolved}.values())[:8]:
                    support.append(({c.id:2},(c.id,)))
            for package,role in support:
                pins=_forced(fixed,package,get,energy)
                if pins is None:
                    continue
                w=weights[key].copy()
                if not any(c.stage==1 for c in focused):
                    w.pop('elegant_cape',None)
                if not any(c.stage>0 for c in focused):
                    w.pop('sightseer',None)
                for i in range(6):
                    variant_weights=w.copy()
                    if discover and i == 3:
                        team = [get(cid)[0] for cid in pins if get(cid)[0].kind == 'pokemon']
                        variant_weights = builder_links.weights_for(team, energy, w)
                    if i%3==1: variant_weights.update(copycat=10,iono=8,may=9,sightseer=8)
                    if i%3==2: variant_weights.update(elegant_cape=11,giant_cape=10,lucky_ice_pop=7)
                    cards=_fill(pins,energy,get,species,line,basics,trainers,variant_weights,i)
                    if cards:
                        raw_candidates.append((cards,role))
            # Imported results only propose cards; all candidates are rechecked
            # under current rules and simulated with the current policy.
            from deck_memory import proposals
            from deck_pilot import describe
            history_sigs=set()
            imported = () if discover else proposals(deck_memory or {},fixed,energy,focus,key,priority,policy=describe(pilot_entry)['id'])
            for rec in imported:
                cards=rec['cards']
                if not all(get(cid)[0] for cid in cards) or not _structure(cards,energy,get,line,fixed):continue
                role=tuple(rec['role'])
                if key!='consistency' and not role:
                    role=next((tuple(r) for _,r in raw_candidates if r and all(cards.get(cid,0)>0 for cid in r)),())
                if key!='consistency' and not role:continue
                raw_candidates.insert(0,(cards,role));history_sigs.add(tuple(sorted(cards.items())))
            ranked=[]
            signatures=set()
            for cards,role in raw_candidates:
                sig=tuple(sorted(cards.items()))
                if sig in signatures or sig in reserved or not _structure(cards,energy,get,line,fixed):
                    continue
                if donors:
                    if not bench.valid(cards, fixed, energy, get, donors):
                        continue
                    role = bench.receivers(cards, energy, get, donors)
                    if not discover and role in used_roles:
                        continue
                signatures.add(sig)
                e=evidence_for(cards,role,key,min(trials,opening_sample))
                if e['failed'] or not e['valid']:
                    continue
                if donors and e['extra3'] < .08:
                    continue
                if (key=='tempo' and e['damage3']<.08) or (key=='energy' and e['extra3']<.08):
                    continue
                ranked.append((_role_score(key,e),sig,cards,role,e))
            if discover:
                ranked = [r for r in ranked if all(distinct_core(r[2], o['cards'], get) for o in options)]
            ranked.sort(key=lambda r:(-r[0],r[1]))
            # Keep different attackers/energizers in the shortlist where possible.
            shortlist=[]
            seen_roles=set()
            if themed and key=='tempo':
                # Keep the Water pivot + recovery package in the race: Suicune's
                # attack depends on both benches, so a passive opponent with
                # no bench systematically underrates it.
                shortlist.extend([row for row in ranked if row[3]==('a4a-020',)
                                  and row[2].get('c1-107',0)==2
                                  and row[2].get('b2-145',0)==2])
                seen_roles.update(row[3] for row in shortlist)
            if key!='consistency':
                for row in ranked:
                    if row[3] not in seen_roles:
                        shortlist.append(row)
                        seen_roles.add(row[3])
                    if len(shortlist)>=5:
                        break
            shortlist=shortlist[:_MATCHUP_SHORTLIST]
            shortlist.extend([x for x in ranked if x not in shortlist][:_MATCHUP_SHORTLIST-len(shortlist)])
            # Test a bounded joint exchange in a real match, not a hand-written
            # synergy score. Keep the candidate count fixed and the role intact.
            package_sigs=set()
            if not donors and search_mode!='Completo' and len(ranked)>=2:
                top=ranked[0]
                for donor in ranked[1:5]:
                    for c in joint_packages(top[2],donor[2],fixed,get,lambda c:_structure(c,energy,get,line,fixed) and all(c.get(x,0)>0 for x in top[3])):
                        sig=tuple(sorted(c.items()))
                        if sig in signatures or sig in reserved:continue
                        signatures.add(sig)
                        e=evidence_for(c,top[3],key,min(trials,opening_sample))
                        if e['failed'] or not e['valid'] or (key=='tempo' and e['damage3']<.08) or (key=='energy' and e['extra3']<.08):continue
                        if len(shortlist)>=_MATCHUP_SHORTLIST:shortlist.pop()
                        shortlist.insert(0,(_role_score(key,e),sig,c,top[3],e));package_sigs.add(sig)
                        if len(package_sigs)>=2:break
                    if len(package_sigs)>=2:break
            # Reserve up to three slots for history; still leave room for new
            # packages and new attackers. No historical win rate enters scoring.
            historical=[r for r in ranked if r[1] in history_sigs][:3]
            shortlist=historical+[r for r in shortlist if r not in historical]
            shortlist=shortlist[:_MATCHUP_SHORTLIST]
            def rank_screen(score,screen):
                if discover and screen:
                    return screen['rate']
                if screen and objective=='competitive':
                    row=next((r for r in screen['rivals'] if r['name']==priority),None)
                    return .6*row['wins']/row['played']+.4*screen['rate'] if row else screen['rate']
                return _matchup_rank(screen,score,priority)+objective_bonus(objective,screen)
            def order(row):return (objective_eligible(objective,row[6],focus),row[0],row[1],row[2])
            def evaluate(rows,rs,n,phase):
                results=runner.many([r[2] for r in rows],rs,n,title+' · '+phase) if rivals else [None]*len(rows)
                return [(screen is not None,rank_screen(score,screen),score,sig,cards,role,screen) for (score,sig,cards,role,e),screen in zip(rows,results)]
            preliminary=evaluate(shortlist,seed,first_games,'triagem')
            trace=[]
            def record(rows,stage,rs,n):
                for row in rows:
                    screen=row[6]
                    trace.append(dict(stage=stage,seed=rs,games_per_rival=n,cards=row[4],joint_package=row[3] in package_sigs,historical=row[3] in history_sigs,role=list(row[5]),wins=screen['wins'] if screen else None,games=screen['games'] if screen else 0,role_score=row[2],focus=focus_summary(screen),rivals=[dict(name=r['name'],wins=r['wins'],played=r['played']) for r in screen['rivals']] if screen else []))
            record(preliminary,'triagem',seed,first_games)
            if search_mode!='Completo' and rivals:
                # Finalists use one new common block; no mixing preliminary wins.
                ordered = sorted(preliminary, key=order, reverse=True)
                winners = ordered[:finalists_n]
                if style == 'Alternativo' and len(winners) > 1:
                    # Reserve a finalist slot for a genuine change of partner.
                    leader = winners[0]
                    if not any(distinct_core(r[4], leader[4], get) for r in winners[1:]):
                        challenger = next((r for r in ordered[finalists_n:] if r[6]
                                           and order(r)[0] == order(leader)[0]
                                           and distinct_core(r[4], leader[4], get)), None)
                        if challenger:
                            winners[-1] = challenger
                # Reuse opening evidence only, never outcomes, on the new seeds.
                lookup={r[1]:r for r in shortlist}
                finals=evaluate([lookup[r[3]] for r in winners],seed+1_000_000,final_games,'finalistas')
                record(finals,'finalistas',seed+1_000_000,final_games)
            else:finals=preliminary
            if donors:
                finals = [r for r in finals if (not rivals or r[6]) and
                          evidence_for(r[4],r[5],key,trials)['extra3'] >= .08]
            if discover:
                finals = [row for row in finals if (not rivals or row[6]) and
                          all(distinct_core(row[4], o['cards'], get) for o in options)]
            if not finals:
                continue
            winner, different = select_finalist(finals, order, get, style)
            _,_,_,sig,cards,role,screen = winner
            # Avoid repeating full opening diagnostics after an interrupted stage.
            dkey=(runner.namespace,'diagnosis',sig,seed,trials)
            if dkey not in opening_cache:
                runner.check();opening_cache[dkey]=_report(cards,energy,catalog,get,raw,trials,seed,line,focus);runner.work_done+=1
            from copy import deepcopy
            diag=deepcopy(opening_cache[dkey])
            if diag['metrics'].get('failed') or not diag['metrics'].get('completed'):
                continue
            evidence=evidence_for(cards,role,key,trials)
            if evidence['failed'] or not evidence['valid']:
                continue
            reserved.add(sig)
            added={cid:n-fixed.get(cid,0) for cid,n in sorted(cards.items()) if n>fixed.get(cid,0)}
            names=', '.join(dict.fromkeys(get(cid)[0].name for cid in role))
            rationale={
                'consistency':'Prioriza colocar a linha principal em jogo sem lotar o baralho de atacantes.',
                'tempo':f'{names} pode atacar enquanto a linha principal ainda está se preparando.',
                'energy':f'{names} faz parte do pacote de Energia. O ensaio conta anexações extras à linha principal, não simples transferências.',
            }[key]
            if key=='energy' and any(get(cid)[0].ability=='wash_out' for cid in cards):
                rationale += ' Vaporeon pode mover Água já anexada, mas essa movimentação não conta como aceleração.'
            if key=='energy' and any(get(cid)[0].effect=='misty' for cid in role):
                rationale += ' Misty depende de moeda; não garante anexação.'
            if donors:
                used_roles.add(role)
                title = title + ' · ' + names
                rationale = bench.reason(donors, role, get)
                rationale += f" Em {evidence['extra3']:.0%} das aberturas, a linha recebeu Água extra até o terceiro turno."
            if different:
                reference = max(finals, key=order)[6]
                rationale += (f" Neste plano, a lista líder venceu {reference['wins']} de "
                              f"{reference['games']} partidas. Esta opção muda o parceiro.")
            if discover:
                link = builder_links.explain(cards, focus, role, energy, get)
                if link:
                    rationale += ' ' + link
            if screen:
                row=next((r for r in screen['rivals'] if r['name']==priority),None)
                if row and row['wins']/row['played']<.5:
                    diag['advice'].insert(0,f'O confronto prioritário ainda foi desfavorável: {row["wins"]}/{row["played"]} vitórias nesta amostra.')
            options.append(dict(name=title,cards=cards,added=added,energy_types=list(energy),diagnosis=diag,alternative_partner=different,
                                screen=screen,roles=_describe_additions(cards,added,focus,get),rationale=rationale,
                                plan_key=key,plan_evidence=evidence,plan_cards=list(role),objective=objective,focus_summary=focus_summary(screen),
                                search=dict(context=runner.namespace,historical_candidates=len(historical),selected_historical=sig in history_sigs,mode=search_mode,workers=runner.workers,opening_candidates=len(ranked),shortlisted=len(shortlist),joint_packages=len(package_sigs),selected_joint_package=sig in package_sigs,trace=trace,completed_games_this_run=runner.games,cached_screens=runner.reused,errors=list(runner.errors))))
            if publish and not discover:publish(list(options))
    if discover:
        options.sort(key=lambda o: (o['alternative_partner'], (o['screen'] or {}).get('rate',0)), reverse=True)
        for i, option in enumerate(options):
            role = option['plan_cards']
            names = ', '.join(dict.fromkeys(get(k)[0].name for k in role if get(k)[0].kind=='pokemon'))
            label = ('Competitiva' if option['screen'] else 'Sugestão') if not i else f'Alternativa {i}'
            if style == 'Alternativo':
                label = 'Outro parceiro' if option['alternative_partner'] else 'Plano'
                label += f' {i+1}'
            elif style == 'Contra-meta':
                label = f'Contra-meta {i+1}'
            option['name'] = label + ' · ' + (names or PLAN_NAMES[option['plan_key']])
        if publish:publish(list(options))
    return options
