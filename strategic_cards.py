"""v0.9.17: conservative strategic features derived from compiled mechanics.
A role is a hypothesis, not a measured win-rate or guaranteed legal action.
Unknown handlers receive no invented effect. Self acceleration != team support.
"""
from collections import Counter, defaultdict

TRAINERS = {
    'pokeball': ('search',), 'research': ('draw',), 'pokemon_communication': ('search',),
    'copycat': ('draw',), 'iono': ('refresh','control'), 'may': ('search',),
    'sightseer': ('draw',), 'serenas_choice': ('search',), 'rare_candy': ('evolution',),
    'lisia': ('search',), 'misty': ('energy_team',), 'electric_generator': ('energy_team',),
    'dawn_move_energy': ('transfer',), 'elemental_switch': ('transfer',),
    'professor_sada': ('recovery_energy',), 'flame_patch': ('recovery_energy',),
    'x_speed': ('mobility',), 'leaf': ('mobility',), 'big_air_balloon': ('mobility',),
    'small_balloon': ('mobility',), 'inflatable_boat': ('mobility',), 'giant_cape': ('survival',), 'elegant_cape': ('survival',),
    'eviolite': ('survival',), 'leaf_cape': ('survival',), 'ancient_booster_capsule': ('survival',),
    'protective_poncho': ('survival',), 'heavy_helmet': ('survival',), 'potion': ('heal',),
    'center_lady': ('heal','status'), 'lucky_ice_pop': ('heal',), 'irida': ('heal',),
    'eevee_bag': ('heal','pressure'), 'leftovers': ('heal',), 'sitrus_berry': ('heal',),
    'lum_berry': ('status',), 'steel_apron': ('survival','status'), 'full_heal': ('status',),
    'cyrus': ('control',), 'sabrina': ('control',), 'mars': ('control',),
    'red_supporter': ('pressure',), 'giovanni': ('pressure',), 'field_blower': ('control',),
}
# Destination type, where known. Separate effects which only help themselves.
TEAM_ABILITY = {'ice_maker':'water','electrocreation':'lightning'}
SELF_ABILITY = {'volt_charge':'lightning','aqua_charge':'water','roar_in_unison':'darkness'}
TEAM_ATTACK = {'zone_water_to_two_bench':'water','zone_psychic_to_two_bench':'psychic',
               'psy_turbo_one_psychic':'psychic','fantasia_force':'psychic'}
SELF_ATTACK = {'growth_spurt':'grass','synthesis':'grass','amass_metal_1':'metal',
               'amass_fighting_2':'fighting','zone_lightning_to_self':'lightning'}
ISSUE_ROLES = {
    'energy_block': ('energy_team','energy_self','transfer','recovery_energy','tempo'),
    'late_attack': ('tempo','energy_team','energy_self','mobility','transfer'),
    'no_attack': ('tempo','energy_team','search','draw','mobility'),
    'focus_absent': ('search','draw','evolution','tempo'),
    'focus_late': ('search','evolution','draw','tempo'),
    'focus_no_attack': ('energy_team','transfer','mobility','survival','tempo'),
    'status_block': ('status','mobility'),
    'reserve': ('reserve','tempo','search'), 'damage': ('tempo','energy_team','energy_self','pressure'),
    'first_damage': ('tempo','energy_team','energy_self'), 'focus_play': ('search','evolution','draw'),
    'focus_damage': ('energy_team','transfer','pressure','search'),
}

def profile(card, zone, mons=(), focus=()):
    """Context-aware roles; fixed damage only, no imaginary damage for conditional attacks."""
    roles=set(); notes=[]; zone=set(zone); targets=tuple(focus) or tuple(mons)
    def typed(kind, seq): return any(m.has_type(kind) for m in seq)
    if card.kind=='pokemon':
        if card.effect=='fossil': return {'roles':(), 'score':0., 'notes':()}
        own=[a for a in card.attacks if set(a.cost)<=zone|{'colorless'}]
        if card.stage==0: roles.add('reserve')
        if any(len(a.cost)<=2 and a.damage>0 for a in own): roles.add('tempo')
        if card.retreat<=1: roles.add('mobility')
        if card.hp>=100: roles.add('survival')
        if any(a.damage>=70 for a in own): roles.add('pressure')
        if any(a.effect in ('draw_1','search_eevee_evolution','find_a_friend') for a in own): roles.add('search')
        gifts=[]
        if card.ability in TEAM_ABILITY and TEAM_ABILITY[card.ability] in zone:
            gifts.append(TEAM_ABILITY[card.ability])
        gifts.extend(TEAM_ATTACK[a.effect] for a in own if a.effect in TEAM_ATTACK and (a.effect!='zone_water_to_two_bench' or 'water' in zone))
        if any(typed(t, targets) for t in gifts): roles.add('energy_team'); notes.append('Pode energizar outro Pokémon compatível; posição e evolução importam.')
        if ((card.ability in SELF_ABILITY and SELF_ABILITY[card.ability] in zone)
                or card.ability=='thunderclap_flash' or any(a.effect in SELF_ATTACK for a in own)):
            roles.add('energy_self'); notes.append('Acelera a si próprio, não diretamente o foco.')
        if card.ability=='wash_out' and 'water' in zone: roles.add('transfer'); notes.append('Move Água já anexada ao Ativo; não gera energia.')
        if any(a.effect=='energizer_wheel' for a in own) and 'darkness' in zone:
            roles.add('transfer')
        if not own and not roles.intersection({'energy_team','transfer','energy_self'}): roles.clear()
        hit=max((a.damage/(1+len(a.cost)) for a in own),default=0)
        return {'roles':tuple(sorted(roles)), 'score':hit/20+min(card.hp,150)/100-.2*card.retreat-.5*card.stage, 'notes':tuple(notes)}
    e=card.effect
    roles.update(TRAINERS.get(e,()))
    conditions={
        'misty': 'water' in zone and typed('water',mons), 'irida': 'water' in zone and typed('water',mons),
        'electric_generator': typed('lightning',mons), 'flame_patch': typed('fire',mons),
        'professor_sada': any('ancient' in m.tags for m in mons),
        'rare_candy': any(m.stage==2 for m in mons), 'elegant_cape': any(m.stage==1 for m in mons),
        'eviolite': any(m.stage==0 for m in mons), 'small_balloon': any(m.stage==0 for m in mons), 'inflatable_boat': typed('water',mons), 'big_air_balloon': any(m.stage==2 for m in mons),
        'leaf_cape': typed('grass',mons), 'steel_apron': typed('metal',mons),
        'ancient_booster_capsule': any('ancient' in m.tags for m in mons),
        'eevee_bag': any(m.evolves_from.casefold()=='eevee' or m.name.casefold()=='eevee' for m in mons),
        'lisia': any(m.stage==0 and m.hp<=50 for m in mons),
        'elemental_switch': bool(zone & {'fire','water','lightning'}),
        'dawn_move_energy': len(mons)>=2,
    }
    if e in conditions and not conditions[e]: roles.clear()
    if e=='elegant_cape': notes.append('+30 HP apenas Estágio 1.')
    if e=='eviolite': notes.append('Proteção apenas de Básicos; não protege evoluções.')
    if e=='copycat': notes.append('Compra conforme a mão adversária; depende do estado.')
    if e=='iono': notes.append('Renova as mãos; não aumenta automaticamente o número de cartas.')
    if e in ('misty','electric_generator'): notes.append('Depende de moeda e alvo elegível.')
    if e in ('dawn_move_energy','elemental_switch'): notes.append('Move energia existente, não gera energia adicional.')
    return {'roles':tuple(sorted(roles)), 'score':0., 'notes':tuple(notes)}


def diagnostic_priorities(screen, priority=None, fallback=()):
    """Weight excess in losses by loss prevalence; terminal board is descriptive only."""
    rows=(screen or {}).get('rivals',())
    if priority and any(r['name']==priority for r in rows): rows=[r for r in rows if r['name']==priority]
    scores=defaultdict(float); evidence=[]
    total=sum(r.get('played',0) for r in rows)
    for row in rows:
        for issue in (row.get('match_diagnostics') or {}).get('issues',()):
            key=issue['key']; delta=issue.get('excess_loss_rate')
            if key not in ISSUE_ROLES: continue
            absolute = delta is None
            signal = issue.get('loss_rate') if absolute else delta
            if signal is None or signal<=0: continue
            weight=signal*row.get('losses',0)/max(total,1)
            if absolute: weight*=.5  # no comparison group; exploratory frequency only
            if not issue.get('sufficient_groups'): weight*=.5
            evidence.append({'rival':row['name'],'issue':key,'excess':delta,'weight':weight,'basis':'loss_frequency' if absolute else 'excess_loss_rate'})
            for role in ISSUE_ROLES[key]: scores[role]+=weight
    for key in fallback:
        for role in ISSUE_ROLES.get(key,()): scores[role]+=.025
    return dict(sorted(scores.items(),key=lambda kv:(-kv[1],kv[0]))),sorted(evidence,key=lambda x:-x['weight'])


def usage_by_card(screen, priority=None):
    rows=(screen or {}).get('rivals',())
    if priority and any(r['name']==priority for r in rows): rows=[r for r in rows if r['name']==priority]
    counts=defaultdict(Counter)
    for row in rows:
        for cid,c in (row.get('match_diagnostics') or {}).get('trainers',{}).items():
            for group in c['groups'].values(): counts[cid].update(group)
    return {cid:c['used']/c['seen'] for cid,c in counts.items() if c['seen']>=8}
