"""Exploratory loss signals. Never use validation to choose a search direction."""
from strategic_cards import ISSUE_ROLES

LABELS = {
    'no_attack': 'Partida sem ataque concluído',
    'late_attack': 'Sem ataque até o fim do segundo turno',
    'energy_block': 'Ataque travado por falta de Energia em algum turno',
    'status_block': 'Ataque travado por sono ou paralisia',
    'focus_absent': 'O Pokémon em foco não entrou em jogo',
    'focus_late': 'Foco fora de jogo até o fim do terceiro turno',
    'focus_no_attack': 'O Pokémon em foco entrou, mas não atacou',
}


def counts(screen, key, rival=None):
    rows = [r for r in screen.get('rivals', []) if not rival or r['name'] == rival]
    if not rows:
        return None
    losses = wins = lost = won = 0
    for r in rows:
        groups = (r.get('match_diagnostics') or {}).get('groups', {})
        loss, win = groups.get('loss', {}), groups.get('win', {})
        if loss.get('games', 0) != r['losses'] or win.get('games', 0) != r['wins']:
            return None
        losses += r['losses']
        wins += r['wins']
        lost += loss.get(key, 0)
        won += win.get(key, 0)
    return lost, losses, won, wins


def signal(screen, priority=None):
    # Require both groups. A missing comparison is not evidence of excess.
    best = None
    for key, label in LABELS.items():
        data = counts(screen, key, priority)
        if not data:
            continue
        lost, losses, won, wins = data
        if min(losses, wins) < 4 or lost < 3:
            continue
        gap = lost/losses - won/wins
        if gap >= .10 and (not best or gap > best['gap']):
            best = dict(key=key, label=label, gap=gap, counts=data, rival=priority)
    return best


def targeted_choices(issue, candidates):
    """Prefer different interventions before repeating a role or an alternate print."""
    roles = ISSUE_ROLES[issue['key']]
    choices, names, covered = [], set(), set()
    for role in roles:
        if role in covered:
            continue
        for card, tags in candidates:
            if role in tags and card.name.casefold() not in names:
                names.add(card.name.casefold())
                choices.append(card.id)
                covered.update(tags)
                break
    return choices


def describe(issue, tested, original, variant):
    if not issue:
        return 'A triagem não encontrou um padrão claro para direcionar uma troca específica.'
    a, n, b, m = issue['counts']
    scope = ' contra ' + issue['rival'] if issue['rival'] else ''
    lines = [f"{issue['label']} na triagem{scope} — {a}/{n} derrotas ({a/n:.0%}) e {b}/{m} vitórias ({b/m:.0%})."]
    if tested:
        lines.append('Treinadores testados individualmente na busca — ' + ', '.join(tested) + '.')
    if variant:
        pairs = [counts(s, issue['key'], issue['rival']) for s in (original, variant)]
        if all(pairs) and all(p[1] for p in pairs):
            x, y = pairs
            lines.append(f'Na validação{scope}, o sinal apareceu em {x[0]}/{x[1]} derrotas da original ({x[0]/x[1]:.0%}) e {y[0]}/{y[1]} da variação ({y[0]/y[1]:.0%}).')
    lines.append('É uma pista, não uma causa comprovada.')
    return ' '.join(lines)
