"""Bounded, reproducible refinement of an already diagnosed Montador option."""
from __future__ import annotations

from collections import Counter

from deck_lab import (
    _HANDLERS, _compatible_reference, _compiler, _energy_tuple, _indexes,
    _line_requirements, _names, _report, _screen, _shape, _static, _structure,
    _trainer_weight,
)
from gameplay_catalog import evolution_line_map

LABELS = {
    'reserve': 'Começar com mais de um Básico',
    'first_damage': 'Causar dano cedo começando em primeiro',
    'damage': 'Causar dano até o 2º turno próprio',
    'focus_play': 'Colocar o foco em jogo até o 3º turno',
    'focus_damage': 'Causar dano com o foco até o 3º turno',
    'matchup': 'Melhorar contra o adversário prioritário',
}
_EFFECTS = ('pokeball','research','pokemon_communication','rare_candy','serenas_choice',
            'copycat','iono','may','sightseer','x_speed','leaf','misty','electric_generator',
            'dawn_move_energy','elemental_switch','cyrus','sabrina','giant_cape','elegant_cape',
            'protective_poncho','center_lady','lucky_ice_pop','irida','eevee_bag','field_blower',
            'eviolite','mars')

def _priority_row(screen, priority):
    return next((row for row in (screen or {}).get('rivals', ())
                 if priority and row['name']==priority), None)


def diagnosis_targets(report, screen=None, priority=None):
    """Read structured evidence, never infer targets from translated prose."""
    m = report.get('metrics') or {}
    if not m.get('completed'):
        return []
    first = m['first']['damage_by_turn_2']
    second = m['second']['damage_by_turn_2']
    targets = []
    if m['opening_only_one_basic'] >= .55:
        targets.append('reserve')
    if first is not None and second is not None and second-first >= .20:
        targets.append('first_damage')
    if m['damage_by_turn_2'] < .55 or m['attack_by_turn_2']-m['damage_by_turn_2'] >= .25:
        targets.append('damage')
    if report.get('focus_ids'):
        if m['focus_play_by_turn_3'] < .65:
            targets.append('focus_play')
        if m['focus_attack_damage_by_turn_3'] < .40:
            targets.append('focus_damage')
    row = _priority_row(screen, priority)
    if row and row['played'] and 2*row['wins'] < row['played']:
        targets.insert(0,'matchup')  # explicit priority takes precedence over passive opening
    # Without a flagged issue, investigate the selected rival, or opening
    # damage if no rival is selected. The UI labels this as a fallback.
    return targets


def _scores(metrics, screen=None, priority=None):
    row = _priority_row(screen, priority)
    return {
        'reserve': 1-metrics['opening_only_one_basic'],
        'first_damage': metrics['first']['damage_by_turn_2'],
        'damage': metrics['damage_by_turn_2'],
        'focus_play': metrics['focus_play_by_turn_3'],
        'focus_damage': metrics['focus_attack_damage_by_turn_3'],
        'matchup': row['wins']/row['played'] if row and row['played'] else None,
    }


def _deck_key(cards):
    return tuple(sorted(cards.items()))


def _basic_score(card, zone):
    hits = [max(a.damage, 40 if a.effect=='both_benches_times_20' else 0)
            - 18*max(0,len(a.cost)-1) for a in card.attacks
            if len(a.cost)<=2 and set(a.cost)<={*zone,'colorless'}]
    if not hits or max(hits)<=0:
        return -1
    # Cover 0/1-energy attacks and cheap pivots, not only HP.
    return max(hits)+.15*min(120,card.hp)-4*card.retreat


def refine_option(option, draft, core, gameplay, *, opponents=(), priority=None,
                  seed=42, trials=128, excluded=()):
    """Try up to two flexible swaps, then check a finalist on fresh paired samples."""
    base = _shape(option['cards'])
    user = _shape(draft)
    zone = _energy_tuple(option['energy_types'])
    catalog,raw = _indexes(core,gameplay)
    get = _compiler(catalog,raw)
    line = evolution_line_map(list(raw.values()))
    focus = tuple(option['diagnosis'].get('focus_ids', ()))
    stage_one = any(c.kind=='pokemon' and c.stage==1 for c in
                    (get(cid)[0] for cid in base) if c)
    fixed = dict(user)
    for cid in (*focus, *option.get('plan_cards', ())):
        if cid in base:
            fixed[cid] = base[cid]
    if (_static(base,zone,get,catalog)[1] or set(fixed)-set(base)
            or not _structure(base,zone,get,line,fixed)):
        return {'reason':'Esta lista não pôde ser refinada sem alterar o núcleo escolhido.'}
    rivals=[]
    for entry in opponents:
        ready=_compatible_reference(entry,get)
        other_zone=_energy_tuple(entry.get('energy_types'))
        if ready and not (base==ready and set(zone)==set(other_zone)):
            rivals.append((str(entry.get('name','Adversário')),ready,other_zone))
        if len(rivals)==3:
            break

    signalled = diagnosis_targets(option['diagnosis'],option.get('screen'),priority)
    target = next((t for t in signalled if t!='matchup' or any(r[0]==priority for r in rivals)),None)
    target = target or ('matchup' if any(r[0]==priority for r in rivals) else 'damage')
    base_names=_names(base,get)
    mons=[get(cid)[0] for cid in base if get(cid)[0].kind=='pokemon']
    parents=_line_requirements(base,get,line,
        use_candy=any(get(cid)[0].effect=='rare_candy' for cid in base))
    slots=[cid for cid,n in sorted(base.items()) if n>fixed.get(cid,0)
           and get(cid)[0].kind!='pokemon' and get(cid)[0].effect!='fossil']
    # Preserve openers and evolutionary packages. Let the search experiment
    # with expendable Trainers and add missing Basic copies or a quick pivot.
    if not slots:
        return {'reason':'Não há cartas de Treinador livres para trocar nesta opção.'}
    allowed={effect:1 for effect in _EFFECTS}
    groups={}
    basic_groups={}
    for cid in sorted(catalog,key=lambda cid:(cid not in base,cid)):
        card=get(cid)[0]
        if not card or base_names[card.name.casefold()]>=2:
            continue
        if card.kind=='pokemon' and card.stage==0:
            score=_basic_score(card,zone)
            if card.name.casefold() in parents:
                score=max(score,0)+25
            if score>=0:
                prev=basic_groups.get(card.name.casefold())
                if prev is None or score>prev[0]:
                    basic_groups[card.name.casefold()] = (score,cid)
        elif (card.effect in allowed and (card.effect!='elegant_cape' or stage_one)
              and _trainer_weight(card,mons,zone,allowed) is not None):
            groups.setdefault(card.effect,cid)
    basics=[cid for _,cid in sorted(basic_groups.values(),key=lambda row:(-row[0],row[1]))[:9]]
    trainers=[groups[x] for x in _EFFECTS if x in groups]
    pool=basics+trainers
    exclude={_deck_key(other) for other in excluded}
    seen={_deck_key(base)}
    def variant(pairs):
        counts=Counter(base)
        for out,inc in pairs:
            counts[out]-=1
            counts[inc]+=1
        counts={cid:n for cid,n in counts.items() if n>0}
        sig=_deck_key(counts)
        if (sig in seen or sig in exclude or any(counts==r[1] and set(zone)==set(r[2]) for r in rivals)
                or not _structure(counts,zone,get,line,fixed)):
            return None
        seen.add(sig)
        return counts

    def opening(cards,n,s):
        report=_report(cards,zone,catalog,get,raw,n,s,line,focus)
        m=report['metrics']
        return m if m and m['completed']==n and not m['failed'] else None

    def duel(cards,n,s):
        try:
            return _screen(cards,zone,rivals,line,get,s,games_per_rival=n,focus_ids=focus)
        except _HANDLERS:
            return None

    # The initial suggestion used up to 1024 opening seeds and batches near
    # seed + 100,000. Both ranges below are independent of those and each other.
    search_seed=seed+1_000_000
    check_seed=seed+3_000_000
    base_open=opening(base,32,search_seed)
    if not base_open:
        return {'reason':'A abertura da lista original não pôde ser reproduzida sem erros.'}
    base_scores=_scores(base_open)
    def opening_rank(m):
        s=_scores(m)
        primary=s[target] if target!='matchup' else 0
        # Make pronounced damage/evolution regression costly already in
        # selection. The holdout still checks this independently.
        penalty = 0
        if focus:
            penalty = (2.5*max(0,base_scores['focus_damage']-s['focus_damage']-.06)
                       + 2.0*max(0,base_scores['focus_play']-s['focus_play']-.06))
        return 2*primary + .32*s['first_damage']+.22*s['damage']+.23*s['reserve']-penalty+(
            .20*s['focus_damage']+.10*s['focus_play'] if focus else 0)
    def evaluate(pairs):
        cards=variant(pairs)
        if cards:
            m=opening(cards,32,search_seed)
            if m:
                return (opening_rank(m), _deck_key(cards), pairs, cards)

    singles=[]
    for inc in pool:
        for out in slots:
            if out!=inc:
                tested=evaluate(((out,inc),))
                if tested:
                    singles.append(tested)
    singles.sort(key=lambda r:(-r[0],r[1]))
    # Include multiple different additions rather than six near-identical swaps.
    diverse=[]
    used=set()
    for row in singles:
        inc=row[2][0][1]
        if inc not in used:
            used.add(inc)
            diverse.append(row)
        if len(diverse)>=8:
            break
    doubles=[]
    for i,a in enumerate(diverse):
        for b in diverse[i:]:
            tested=evaluate(a[2]+b[2])
            if tested:
                doubles.append(tested)
    candidates=sorted(singles+doubles,key=lambda r:(-r[0],len(r[2]),r[1]))
    shortlist=candidates[:6]
    if not shortlist:
        return {'reason':'Nenhuma troca válida e distinta preservou suas cartas e a Zona de Energia.'}
    base_screen=duel(base,24,search_seed) if rivals else None
    base_row=_priority_row(base_screen,priority)
    finalists=[]
    for score,sig,pairs,cards in shortlist:
        screen=duel(cards,24,search_seed) if rivals else None
        if rivals and (not base_screen or not screen):
            continue
        row=_priority_row(screen,priority)
        shift=(screen['wins']-base_screen['wins'])/screen['games'] if screen else 0
        local=(row['wins']-base_row['wins'])/row['played'] if row and base_row else 0
        if target=='matchup' and not row:
            continue
        finalists.append((score+.35*shift+(3 if target=='matchup' else .40)*local,pairs,cards))
    if not finalists:
        return {'reason':'As trocas não completaram partidas comparáveis contra os mesmos rivais.'}
    _,pairs,cards=max(finalists,key=lambda r:r[0])

    n=max(128,min(int(trials),512))
    ma,mb=opening(base,n,check_seed),opening(cards,n,check_seed)
    sa,sb=(duel(base,64,check_seed),duel(cards,64,check_seed)) if rivals else (None,None)
    if not ma or not mb or (rivals and (not sa or not sb)):
        return {'reason':'Não foi possível validar as duas listas nas mesmas condições.'}
    a,b=_scores(ma,sa,priority),_scores(mb,sb,priority)
    lead=b[target]-a[target]
    reasons=[]
    if lead < .04999:
        reasons.append('O indicador principal não ganhou pelo menos 5 pontos percentuais na validação.')
    if sa and sb:
        ar=_priority_row(sa,priority); br=_priority_row(sb,priority)
        if sb['rate'] < sa['rate']-.05 or (ar and br and br['wins']<ar['wins']-3):
            reasons.append('Houve perda de vitórias na simulação de confronto.')
    if focus and (b['focus_damage']<a['focus_damage']-.10 or b['focus_play']<a['focus_play']-.10):
        reasons.append('A linha principal perdeu mais de 10 pontos percentuais em presença ou dano cedo.')
    return {
        'target':target,'diagnosed':signalled,'recommended':not reasons,'cautions':reasons,
        'cards':cards,'energy_types':list(zone),'focus':list(focus),'trials':n,
        'evaluated':len(candidates),
        'added':dict(Counter(cards)-Counter(base)), 'removed':dict(Counter(base)-Counter(cards)),
        'before':a,'after':b,'screen_before':sa,'screen_after':sb,
    }
