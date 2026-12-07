"""Explicit optimization objectives and conservative direct Energy coverage.
Direct coverage is not a full proof of viability: external Energy effects,
attack conditions and the pilot can change feasibility. No hidden card data.
"""
from itertools import combinations

OBJECTIVES = {
    'protagonist': 'Protagonista — Pokémon escolhido como atacante principal',
    'shared': 'Protagonismo compartilhado — dividir ataques com parceiros',
    'competitive': 'Máxima competitividade — preservar cartas, priorizar vitórias',
    'support': 'Suporte estratégico — priorizar presença, não ataques',
}
ENERGIES = ('grass','fire','water','lightning','psychic','fighting','darkness','metal')


def energy_review(focus, zone):
    """All focus cards must have at least one directly payable attack for attacker plans."""
    focus = [c for c in focus if c and c.kind == 'pokemon']
    zone = tuple(zone)
    def payable(c,z):
        return any(set(a.cost) <= set(z)|{'colorless'} for a in c.attacks)
    blocked = [c.name for c in focus if not payable(c,zone)]
    candidates = [z for n in (1,2,3) for z in combinations(ENERGIES,n)
                  if all(payable(c,z) for c in focus)] if focus else []
    candidates.sort(key=lambda z:(len(z), -len(set(z)&set(zone)), z))
    return {'blocked':blocked, 'suggested':list(candidates[0]) if candidates else [],
            'compatible_zones':[list(z) for z in candidates[:8]]}


def focus_summary(screen):
    """Observed full-match engagement, not causality or measured ability utility."""
    games=absent=idle=attacks=focus_attacks=0
    for row in (screen or {}).get('rivals',()):
        d=row.get('match_diagnostics') or {}
        if not d.get('focus_ids'): continue
        for g in d.get('groups',{}).values():
            games+=g.get('games',0); absent+=g.get('focus_absent',0)
            idle+=g.get('focus_no_attack',0); attacks+=g.get('attacks',0)
            focus_attacks+=g.get('focus_attacks',0)
    return {'games':games, 'presence':(games-absent)/games if games else None,
            'attack_presence':(games-absent-idle)/games if games else None,
            'attack_share':focus_attacks/attacks if attacks else None,
            'focus_attacks':focus_attacks,'attacks':attacks}


def objective_bonus(objective, screen):
    s=focus_summary(screen)
    p=s['presence'] or 0; a=s['attack_presence'] or 0; share=s['attack_share'] or 0
    if not s['games']: return 0
    if objective=='protagonist': return .12*a+.16*share
    if objective=='shared': return .08*a+.05*share
    if objective=='support': return .12*p
    return 0


def focus_cautions(objective, before, after, a, b):
    if objective=='competitive': return []
    if objective=='support':
        return ['A presença do foco caiu mais de 10 p.p.; função de suporte ainda não validada.'] if b['focus_play']<a['focus_play']-.10 or (before['presence'] is not None and after['presence'] is not None and after['presence']<before['presence']-.10) else []
    limit=.10 if objective=='protagonist' else .25
    reasons=[]
    if b['focus_damage']<a['focus_damage']-limit or b['focus_play']<a['focus_play']-limit:
        reasons.append('A linha principal perdeu mais de '+str(round(limit*100))+' p.p. em presença ou dano cedo.')
    for k in ('attack_presence','attack_share'):
        x,y=before[k],after[k]
        if x is not None and y is not None and y<x-limit:
            reasons.append('A participação ofensiva do foco caiu além do limite do objetivo.')
            break
    if objective=='protagonist' and after['attack_share'] is not None and after['attack_share']<.5:
        reasons.append('O foco realizou menos da metade dos ataques registrados.')
    if objective=='shared' and after['attack_presence'] is not None and after['attack_presence']<.25:
        reasons.append('O foco atacou em menos de 25% das partidas.')
    return reasons


def objective_eligible(objective, screen, focus):
    """Absolute, observed objective checks; no claim of causal support value."""
    if objective=='competitive' or not focus: return bool(screen)
    s=focus_summary(screen)
    if not s['games']: return False
    if objective=='protagonist': return (s['attack_share'] or 0)>=.5
    if objective=='shared': return (s['attack_presence'] or 0)>=.25
    if objective=='support': return (s['presence'] or 0)>=.65
    return False
