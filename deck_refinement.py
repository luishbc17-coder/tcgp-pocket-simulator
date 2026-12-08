"""Bounded, reproducible refinement of an already diagnosed Montador option."""
from __future__ import annotations

from collections import Counter, defaultdict
from strategic_cards import profile, diagnostic_priorities, usage_by_card
from deck_objectives import OBJECTIVES, energy_review, focus_summary, objective_bonus, focus_cautions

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
    'overall': 'Melhorar a taxa de vitória geral',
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
        'overall': screen['rate'] if screen else None,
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
                  seed=42, trials=128, excluded=(), battle_games=128, objective="protagonist", allow_indirect=False, pilot_entry=None):
    """Explore contextual single swaps and structural packages; validate a finalist on fresh seeds."""
    base = _shape(option['cards'])
    user = _shape(draft)
    zone = _energy_tuple(option['energy_types'])
    catalog,raw = _indexes(core,gameplay)
    get = _compiler(catalog,raw)
    line = evolution_line_map(list(raw.values()))
    focus = tuple(option['diagnosis'].get('focus_ids', ()))
    if objective not in OBJECTIVES: raise ValueError('Objetivo inválido')
    energy_check=energy_review([get(cid)[0] for cid in focus],zone)
    if energy_check['blocked'] and objective in ('protagonist','shared') and not allow_indirect:
        return {'reason':'Foco sem ataque pagável diretamente com a Zona atual. Corrija a Energia ou habilite a hipótese de energização indireta.', 'energy_review':energy_check}
    stage_one = any(c.kind=='pokemon' and c.stage==1 for c in
                    (get(cid)[0] for cid in base) if c)
    fixed = dict(user)
    for cid in focus:
        if cid in base:
            fixed[cid] = max(fixed.get(cid,0),base[cid])
    if (_static(base,zone,get,catalog)[1] or any(base.get(cid,0)<n for cid,n in fixed.items())
            or not _structure(base,zone,get,line,fixed)):
        return {'reason':'Esta lista não pôde ser refinada sem alterar o núcleo escolhido.'}
    rivals=[]
    for entry in sorted(opponents,key=lambda entry: str(entry.get("name","Adversário"))!=priority):
        ready=_compatible_reference(entry,get)
        other_zone=_energy_tuple(entry.get('energy_types'))
        if ready and not (base==ready and set(zone)==set(other_zone)):
            rivals.append((str(entry.get('name','Adversário')),ready,other_zone))
        if len(rivals)==3:
            break

    signalled = diagnosis_targets(option['diagnosis'],option.get('screen'),priority)
    target = next((t for t in signalled if t!='matchup' or any(r[0]==priority for r in rivals)),None)
    target = target or ('matchup' if any(r[0]==priority for r in rivals) else 'damage')
    if objective=='competitive' and rivals: target='matchup' if any(r[0]==priority for r in rivals) else 'overall'
    role_weights,evidence=diagnostic_priorities(option.get('screen'),priority,signalled)
    usage=usage_by_card(option.get('screen'),priority)
    mons=[get(cid)[0] for cid in base if get(cid)[0].kind=='pokemon']
    focused=[get(cid)[0] for cid in focus if cid in base]
    known=[c for cid in sorted(catalog) for c in [get(cid)[0]] if c]
    species=defaultdict(list)
    for c in known:
        if c.kind=='pokemon' or c.effect=='fossil': species[c.name.casefold()].append(c)
    def info(c): return profile(c,zone,mons,focused)
    def candidate_role(c):
        roles=info(c)['roles']
        # A support Pokémon must not disappear into the generic tempo bucket.
        return next((r for r in ('energy_team','transfer','energy_self','recovery_energy') if r in roles),
                    next((r for r in role_weights if r in roles),next(iter(roles),'other')))
    def relevance(c):
        p=info(c)
        return sum(role_weights.get(r,0) for r in p['roles']) + .06*p['score']
    free=[cid for cid,n in base.items() if n>fixed.get(cid,0)]
    def removal_rank(cid):
        c=get(cid)[0]
        # Low use only informs exploration, never proves a card is bad.
        return relevance(c)+.35*usage.get(cid,.5)+(.20 if c.kind=='pokemon' else 0)
    slots=sorted(free,key=lambda cid:(removal_rank(cid),cid))
    if not slots:
        return {'reason':'Todas as cartas estão fixadas; não há espaço para refinamento.'}
    base_names=_names(base,get)
    by_role=defaultdict(list); added_names=set()
    for c in sorted(known,key=lambda c:(-relevance(c),c.id not in base,c.id)):
        if not info(c)['roles'] or base_names[c.name.casefold()]>=2: continue
        # Preserve diversity across effect types, not alternate artwork.
        k=(c.name.casefold(),c.effect,c.ability,c.attacks)
        if k in added_names: continue
        added_names.add(k)
        for r in info(c)['roles']: by_role[r].append(c)
    pool={}
    for role in dict.fromkeys([*role_weights,'energy_team','transfer','tempo','survival','draw','search','mobility','heal','control']):
        group=by_role[role]
        representatives=group[:3]+[c for c in group if c.kind!='pokemon'][:2]
        if role=='energy_team': representatives += [c for c in group if c.kind=='pokemon' and c.stage>0][:2]
        for c in representatives: pool[c.id]=c
    # Reserve explicit head-to-head alternatives for common strategic effects.
    for effect in ('copycat','iono','giant_cape','elegant_cape','misty','dawn_move_energy','elemental_switch'):
        c=next((c for c in known if c.effect==effect and info(c)['roles'] and base_names[c.name.casefold()]<2),None)
        if c: pool[c.id]=c
    exclude={_deck_key(other) for other in excluded}
    seen={_deck_key(base)}
    def variant(pairs):
        counts=Counter(base)
        for out,inc in pairs:
            counts[out]-=1; counts[inc]+=1
        if any(n<0 for n in counts.values()): return None
        counts={cid:n for cid,n in counts.items() if n>0}
        sig=_deck_key(counts)
        if (sig in seen or sig in exclude or any(counts==r[1] and set(zone)==set(r[2]) for r in rivals)
                or not _structure(counts,zone,get,line,fixed)):
            return None
        seen.add(sig)
        return counts

    # Build evolutionary packages from exact parent names, with a full line.
    def package(c):
        result=[c.id]; parent=c
        while parent.stage:
            eligible=[p for p in species.get(parent.evolves_from.casefold(),()) if p.stage==parent.stage-1]
            if not eligible: return None
            parent=max(eligible,key=lambda p:(p.id in base,relevance(p),p.id))
            if not any(get(cid)[0].name.casefold()==parent.name.casefold() for cid in base): result.append(parent.id)
        return result
    # Removal multisets include second copies and whole non-pinned lines.
    removals=[cid for cid in slots[:10] for _ in range(base[cid]-fixed.get(cid,0))]
    # Include secondary Pokémon even if their usage heuristic is high.
    for cid in slots:
        if get(cid)[0].kind=='pokemon' and cid not in removals:
            removals.extend([cid]*(base[cid]-fixed.get(cid,0)))
    def opening(cards,n,s):
        report=_report(cards,zone,catalog,get,raw,n,s,line,focus)
        m=report['metrics']
        return m if m and m['completed']==n and not m['failed'] else None

    def duel(cards,n,s):
        try:
            return _screen(cards,zone,rivals,line,get,s,games_per_rival=n,focus_ids=focus,pilot_entry=pilot_entry)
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
        primary=s[target] if target not in ('matchup','overall') else 0
        # Make pronounced damage/evolution regression costly already in
        # selection. The holdout still checks this independently.
        penalty = 0
        if focus and objective in ('protagonist','shared'):
            penalty = (2.5*max(0,base_scores['focus_damage']-s['focus_damage']-.06)
                       + 2.0*max(0,base_scores['focus_play']-s['focus_play']-.06))
        if objective=='shared': penalty*=.5
        return 2*primary + .32*s['first_damage']+.22*s['damage']+.23*s['reserve']-penalty+(
            .20*s['focus_damage']+.10*s['focus_play'] if focus else 0)
    def evaluate(pairs):
        cards=variant(pairs)
        if cards:
            m=opening(cards,32,search_seed)
            if m:
                return (opening_rank(m), _deck_key(cards), pairs, cards)

    singles=[]; packages=[]; candidate_meta={}
    def save(pairs, role, destination):
        tested=evaluate(pairs)
        if tested:
            destination.append(tested); candidate_meta[tested[1]]=role
    # Every proposed role gets a chance, rather than selecting only passive-opening winners.
    for inc,c in pool.items():
        if c.kind=='pokemon' and c.stage>0 and len(package(c) or ())!=1: continue
        role=candidate_role(c)
        outs=slots[:5]
        if c.kind=='pokemon': outs=list(dict.fromkeys(outs+[cid for cid in slots if get(cid)[0].kind=='pokemon']))
        # Explicit same-role substitutions, including capes and hand refresh.
        if c.kind!='pokemon': outs=list(dict.fromkeys(outs+[cid for cid in slots if set(info(c)['roles'])&set(info(get(cid)[0])['roles'])]))
        for out in outs[:9]:
            if out!=inc: save(((out,inc),),role,singles)
    singles.sort(key=lambda r:(-r[0],r[1]))
    # Packages can replace secondary Pokémon or add a stage 1/2 line (up to 3 slots).
    from itertools import combinations
    for c in [x for x in pool.values() if x.kind=='pokemon']:
        pack=package(c)
        if not pack: continue
        if len(pack)==1 and base.get(c.id,0)==0 and c.stage==0: pack=[c.id,c.id]
        if len(pack)<2 or len(pack)>3: continue
        role=candidate_role(c)
        choices=sorted(set(combinations(removals,len(pack))),key=lambda outs:(-sum(get(cid)[0].kind=='pokemon' for cid in outs),sum(removal_rank(cid) for cid in outs),outs))
        count=0
        for outs in choices:
            if len(set(outs))<len(outs) and any(outs.count(cid)>base[cid]-fixed.get(cid,0) for cid in set(outs)): continue
            before=len(packages)
            save(tuple(zip(outs,pack)),role,packages)
            count+=len(packages)-before
            if count>=3: break
    # Combine the best independent single swaps, including different roles.
    diverse=[]; used=set()
    for row in singles:
        inc=row[2][0][1]
        if inc not in used:
            used.add(inc); diverse.append(row)
        if len(diverse)>=6: break
    for i,a in enumerate(diverse):
        for b in diverse[i:]:
            save(a[2]+b[2],candidate_meta[a[1]],packages)
    candidates=sorted(singles+packages,key=lambda r:(-r[0],len(r[2]),r[1]))
    shortlist=[]; roles=set(); additions=set()
    def add(row):
        if row not in shortlist: shortlist.append(row)
    for desired in ('energy_team','transfer','energy_self','tempo','survival','search','draw'):
        row=next((x for x in candidates if candidate_meta[x[1]]==desired),None)
        if row: add(row); roles.add(desired)
    for row in candidates:
        if len(shortlist)>=7: break
        role=candidate_meta[row[1]]
        if role not in roles: add(row); roles.add(role)
        if len(shortlist)>=7: break
    for row in sorted(packages,key=lambda r:(-r[0],r[1])):
        if any(get(cid)[0].kind=='pokemon' for _,cid in row[2]):
            ids=tuple(sorted(cid for _,cid in row[2]))
            if ids not in additions: add(row); additions.add(ids)
        if len(shortlist)>=10: break
    for row in candidates:
        if len(shortlist)>=20: break
        add(row)
    if not shortlist:
        return {'reason':'Nenhuma troca válida e distinta preservou suas cartas e a Zona de Energia.'}
    # Search on real matchups, not passive openings. Retain single-swap evidence.
    search_games=32
    base_screen=duel(base,search_games,search_seed) if rivals else None
    base_row=_priority_row(base_screen,priority)
    finalists=[]; experiments=[]
    for score,sig,pairs,cards in shortlist:
        screen=duel(cards,search_games,search_seed) if rivals else None
        if rivals and (not base_screen or not screen): continue
        row=_priority_row(screen,priority)
        shift=screen['rate']-base_screen['rate'] if screen else 0
        local=row['wins']/row['played']-base_row['wins']/base_row['played'] if row and base_row else 0
        if target=='matchup' and not row: continue
        rank=(.6*local+.4*shift if target=='matchup' else .65*shift+.35*local) + objective_bonus(objective,screen) if screen else score
        experiments.append({'added':dict(Counter(cards)-Counter(base)), 'removed':dict(Counter(base)-Counter(cards)),
            'role':candidate_meta[sig], 'single_swap':sum((Counter(cards)-Counter(base)).values())==1,
            'win_delta':shift if screen else None,'priority_delta':local if row else None,
            'games':screen['games'] if screen else 0,'opening_rank':score})
        finalists.append((rank,score,pairs,cards))
    if not finalists:
        return {'reason':'As trocas não completaram partidas comparáveis contra os mesmos rivais.'}
    # Independent intermediate stage, then up to three fixed holdout finalists.
    # The best holdout is selected for display: a further confirmation is needed.
    n=max(64,min(int(trials),1024)); n+=n%2
    battle_games=max(64,min(512,int(battle_games))); battle_games+=battle_games%2
    middle_seed=seed+2_000_000
    finalists.sort(key=lambda r:(r[0],r[1]),reverse=True)
    intermediate=[]
    for rank,score,pairs,cards in finalists[:6]:
        mid=duel(cards,64,middle_seed) if rivals else None
        if rivals and not mid: continue
        row=_priority_row(mid,priority)
        merit=(.6*row['wins']/row['played']+.4*mid['rate'] if row else mid['rate'])+objective_bonus(objective,mid) if mid else score
        intermediate.append((merit,score,pairs,cards))
    intermediate.sort(key=lambda r:(r[0],r[1]),reverse=True)
    ma=opening(base,n,check_seed)
    sa=duel(base,battle_games,check_seed) if rivals else None
    if not ma or (rivals and not sa):
        return {'reason':'Não foi possível validar a lista original.'}
    a=_scores(ma,sa,priority)
    base_focus=focus_summary(sa)
    validated=[]
    for _,score,pairs,cards in intermediate[:3]:
        mb=opening(cards,n,check_seed)
        sb=duel(cards,battle_games,check_seed) if rivals else None
        if not mb or (rivals and not sb): continue
        b=_scores(mb,sb,priority)
        lead=b[target]-a[target]
        reasons=[]
        if not rivals: reasons.append('Sem confrontos completos: melhoria de competitividade não validada.')
        if lead < .04999: reasons.append('O indicador principal não ganhou pelo menos 5 pontos percentuais na validação.')
        if sa and sb:
            ar=_priority_row(sa,priority); br=_priority_row(sb,priority)
            if sb['rate'] < sa['rate'] or (ar and br and br['wins']<ar['wins']):
                reasons.append('Houve perda de vitórias na simulação de confronto.')
        after_focus=focus_summary(sb)
        if focus: reasons.extend(focus_cautions(objective,base_focus,after_focus,a,b))
        rank=(.6*lead+.4*(sb['rate']-sa['rate']) if target=='matchup' and sb else lead)+objective_bonus(objective,sb)
        validated.append(dict(cards=cards,b=b,screen=sb,focus=after_focus,reasons=reasons,rank=rank,
                              added=dict(Counter(cards)-Counter(base)),removed=dict(Counter(base)-Counter(cards))))
    if not validated: return {'reason':'Nenhum finalista completou a validação.'}
    best=max(validated,key=lambda v:(not v['reasons'],v['rank']))
    cards,b,sb,reasons=best['cards'],best['b'],best['screen'],best['reasons']
    alternatives=[dict(cards=v['cards'],added=v['added'],removed=v['removed'],after=v['b'],
                       win_rate=v['screen']['rate'] if v['screen'] else None,focus=v['focus'],
                       recommended=not v['reasons'],cautions=v['reasons']) for v in validated]
    return {
        'objective':objective,'energy_review':energy_check,'focus_before':base_focus,'focus_after':best['focus'],
        'intermediate_seed':middle_seed,'intermediate_count':len(intermediate),'finalists':alternatives,
        'target':target,'diagnosed':signalled,'recommended':not reasons,'cautions':reasons,
        'cards':cards,'energy_types':list(zone),'focus':list(focus),'trials':n,
        'evaluated':len(candidates),'battle_games':battle_games,'screened':len(experiments),
        'diagnostic_evidence':evidence,'observed_usage':usage,'role_priorities':role_weights,'experiments':experiments,
        'added_profiles':{cid:profile(get(cid)[0],zone,[get(x)[0] for x in cards if get(x)[0].kind=='pokemon'],focused) for cid in Counter(cards)-Counter(base)},
        'search_seed':search_seed,'validation_seed':check_seed,
        'baseline_cards':base, 'preferred_cards':base if reasons else cards,
        'added':dict(Counter(cards)-Counter(base)), 'removed':dict(Counter(base)-Counter(cards)),
        'before':a,'after':b,'screen_before':sa,'screen_after':sb,
    }
