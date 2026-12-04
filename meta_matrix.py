"""Audited, bounded round-robin meta matrix for TCG Pocket Lab v0.9.5.

Every unordered pair appears once. Results are technical heuristics rather
than metagame probabilities. A pair failing compatibility or auditing never
contributes synthetic wins to the ranking; incomplete matrices are unranked.
"""
from __future__ import annotations

from collections import Counter
from itertools import combinations
from typing import Callable

from battle_engine import RuleError, UnsupportedEffect
from matchup_compatibility import inspect_deck, load_compiled_deck
from deck_identity import describe_compiled, describe_selection
from battle_audit import AuditedBattle
from batch_runner import MODE_AGENTS, run_technical_batch, verify_engine_compatibility
from gameplay_catalog import evolution_line_map
from meta_decks import DECKS as REGISTERED_DECKS

MAX_MATRIX_DECKS = len(REGISTERED_DECKS)
MAX_GAMES_PER_PAIR = 100
MAX_TOTAL_MATRIX_GAMES = 2500
MAX_COMPACT_MATRIX_GAMES = 100_000


def build_matrix_plan(presets: dict[str, dict], core: list[dict],
                      gameplay: list[dict]) -> dict:
    """Check all distinct pairings without simulating anything."""
    if not isinstance(presets, dict) or not 2 <= len(presets) <= MAX_MATRIX_DECKS:
        raise ValueError(f'Selecione entre 2 e {MAX_MATRIX_DECKS} decks diferentes')
    rows = []
    signatures = {}
    # Inspect only records this deck needs. The authoritative inspector still
    # validates every selected card and retains the same missing-ID semantics.
    core_by_id = {c['id']:c for c in core}
    gameplay_by_id = {c['id']:c for c in gameplay if c.get('id')}
    for slug, deck in presets.items():
        counts = deck.get('cards') if isinstance(deck, dict) else None
        ids = counts if isinstance(counts, dict) else ()
        diag = inspect_deck(deck, [core_by_id[c] for c in ids if c in core_by_id],
                            [gameplay_by_id[c] for c in ids if c in gameplay_by_id])
        identity = describe_selection(deck, deck.get('name', slug))
        signatures[slug] = identity['signature']
        reasons = list(diag['issues'])
        if deck.get('simulation_blocked_reason'):
            reasons.append(deck['simulation_blocked_reason'])
        reasons.extend(f"{card['name']}: {card['reason']}"
                       for card in diag['cards'] if card['status'] == 'bloqueada')
        rows.append({'slug':slug, 'name':deck.get('name',slug),
                     'signature':identity['signature'],
                     'energy_types':list(deck.get('energy_types', [])),
                     'supported':diag['supported'], 'total':diag['total'],
                     'ready':bool(diag['technical_demo_ready']) and not bool(deck.get('simulation_blocked_reason')), 
                     'reasons':reasons[:12]})
    lookup = {r['slug']: r for r in rows}
    pairs = []
    for left_slug, right_slug in combinations(presets, 2):
        left = lookup[left_slug]
        right = lookup[right_slug]
        reasons = []
        incompatible = not left['ready'] or not right['ready']
        if not left['ready']:
            reasons += [f"{left['name']}: {msg}" for msg in left['reasons']]
        if not right['ready']:
            reasons += [f"{right['name']}: {msg}" for msg in right['reasons']]
        duplicate = signatures[left_slug] == signatures[right_slug]
        if duplicate:
            reasons.append('As duas listas têm a mesma composição e energia')
        status = 'blocked' if incompatible or duplicate else 'ready'
        pairs.append({'left_slug':left_slug, 'right_slug':right_slug,
                      'left_name':left['name'], 'right_name':right['name'],
                      'left_signature':signatures[left_slug],
                      'right_signature':signatures[right_slug],
                      'status':status, 'reasons':reasons[:14],
                      'duplicate':duplicate, 'duplicate_only':duplicate and not incompatible,
                      'incompatible':incompatible})
    return {'decks':rows, 'pairs':pairs,
            'total_pairs':len(pairs),
            'ready_pairs':sum(x['status']=='ready' for x in pairs),
            'blocked_pairs':sum(x['status']=='blocked' for x in pairs),
            'duplicate_pairs':sum(x['duplicate_only'] for x in pairs),
            'incompatible_pairs':sum(x['incompatible'] for x in pairs)}


def summarize_matrix(plan: dict, pairs: list[dict]) -> dict:
    """Pure score computation. Score is win + 0.5 draw, not win percentage."""
    stats = {d['slug']: {'slug':d['slug'], 'name':d['name'],
              'wins':0, 'losses':0, 'draws':0, 'games':0, 'score':0.0,
              'played_pairs':0, 'expected_pairs':len(plan['decks'])-1}
             for d in plan['decks']}
    first_wins = second_wins = draws = 0
    complete = 0
    for pair in pairs:
        if pair['status'] != 'completed':
            continue
        complete += 1
        wins = pair['outcomes']
        n = pair['completed']
        left, right = stats[pair['left_slug']], stats[pair['right_slug']]
        for entry, w, l in ((left,wins['left'],wins['right']),
                            (right,wins['right'],wins['left'])):
            entry['wins'] += w
            entry['losses'] += l
            entry['draws'] += wins['draw']
            entry['score'] += w + 0.5 * wins['draw']
            entry['games'] += n
            entry['played_pairs'] += 1
        spl = pair['first_player_splits']
        first_wins += spl['left_first']['left'] + spl['right_first']['right']
        second_wins += spl['left_first']['right'] + spl['right_first']['left']
        draws += spl['left_first']['draw'] + spl['right_first']['draw']
    full = (complete == plan['total_pairs'] and
            all(x['status'] == 'completed' for x in pairs))
    rankings = []
    for row in stats.values():
        n = row['games']
        row['score_pct'] = round(100 * row['score'] / n, 2) if n else None
        row['win_pct'] = round(100 * row['wins'] / n, 2) if n else None
        row['complete_coverage'] = row['played_pairs'] == row['expected_pairs']
        row['rank'] = None
        rankings.append(row)
    rankings.sort(key=lambda r: (-(r['score_pct'] if r['score_pct'] is not None else -1),
                                  -r['wins'],r['name'].casefold()))
    if full:
        for index, row in enumerate(rankings, 1):
            row['rank'] = (next((prev['rank'] for prev in rankings[:index-1]
                                if prev['score_pct'] == row['score_pct']), index))
    total_decided = first_wins + second_wins + draws
    return {
        'ranking':rankings, 'ranking_complete':full,
        'completed_pairs':complete, 'total_pairs':plan['total_pairs'],
        'first_player':{'first_wins':first_wins, 'second_wins':second_wins,
                        'draws':draws, 'games':total_decided,
                        'first_win_pct':round(first_wins*100/total_decided,2)
                        if total_decided else None,
                        'second_win_pct':round(second_wins*100/total_decided,2)
                        if total_decided else None},
    }


def matrix_pair_slot(i: int, j: int) -> int:
    """Keep registered pre-Torneio replay seeds and allocate new pairs safely."""
    i, j = sorted((i, j))
    if j < 7:
        return i * 7 + j
    if j < 11:
        return 49 + i * 11 + j
    if j < 51:
        return 512 + i * 32 + j
    # Unused by all historical registered pairs, fixed independently of field size.
    return 4096 + j * (j - 1) // 2 + i


def _run_compact_pair(left, right, lines, games, seed, agent_type) -> dict:
    """Same rounds and audit as the detailed runner, without per-round reports.

    `left` and `right` are verified (roster, energy tuple) prepared once per
    deck. Keep local Battle.log for rule handling, but never retain it between
    games. Compact problems retain seed/round and a short error, not raw events.
    """
    counts = Counter()
    first = {'left_first': Counter(), 'right_first': Counter()}
    seating = {'left_as_p0': Counter(), 'left_as_p1': Counter()}
    errors = []
    total_turns = total_actions = 0
    for idx in range(games):
        # Match the detailed runner's deterministic four-round schedule.
        reverse = (idx // 2) % 2 == 1
        left_first = idx % 2 == 0
        left_seat = int(reverse)
        first_seat = left_seat if left_first else 1-left_seat
        a, b = (right, left) if reverse else (left, right)
        try:
            agents = (agent_type(lines), agent_type(lines))
            for agent, (roster, _energy) in zip(agents, (a, b)):
                if hasattr(agent, 'configure_own_deck'):
                    agent.configure_own_deck(roster)
            battle = AuditedBattle(a[0], b[0], a[1], b[1], seed=seed+idx,
                                   force_first=first_seat, collect_trace=False)
            while not battle.finished:
                agents[battle.current].play_turn(battle)
            outcome = ('draw' if battle.winner is None else
                       'left' if battle.winner == left_seat else 'right')
            counts[outcome] += 1
            first['left_first' if left_first else 'right_first'][outcome] += 1
            seating['left_as_p1' if reverse else 'left_as_p0'][outcome] += 1
            total_turns += battle.turn
            total_actions += battle.checked_actions
        except (RuleError, ValueError, IndexError, AssertionError, TypeError) as exc:
            errors.append({'round':idx+1, 'seed':seed+idx, 'first_player':first_seat,
                           'type':type(exc).__name__, 'message':str(exc)[:500]})
            if isinstance(exc, TypeError) or len(errors) >= 10:
                break
    outcomes = ('left', 'right', 'draw')
    valid = sum(counts.values())
    return {'completed':valid, 'failed':len(errors), 'errors':errors,
            'outcomes':{o:counts[o] for o in outcomes},
            'first_player_splits':{k:{o:v[o] for o in outcomes} for k,v in first.items()},
            'seating_splits':{k:{o:v[o] for o in outcomes} for k,v in seating.items()},
            'average_half_turns':round(total_turns/valid, 3) if valid else None,
            'checked_actions':total_actions}


def _prepare_compact_decks(presets, plan, gameplay):
    """Compile each participating roster at most once; preserve per-deck errors."""
    ids = {c['id']:c for c in gameplay if c.get('id')}
    participants = {slug for pair in plan['pairs'] if pair['status'] == 'ready'
                    for slug in (pair['left_slug'], pair['right_slug'])}
    cache, errors = {}, {}
    for slug in participants:
        deck = presets[slug]
        try:
            roster = load_compiled_deck(deck, [ids[c] for c in deck['cards'] if c in ids])
            energy = tuple(deck['energy_types'])
            describe_compiled(roster, energy, deck, fallback_name=deck.get('name', slug))
            cache[slug] = (roster, energy)
        except (RuleError, ValueError, KeyError, IndexError, AssertionError,
                TypeError, AttributeError, RuntimeError) as exc:
            errors[slug] = exc
    return cache, errors


def run_meta_matrix(presets: dict[str, dict], core: list[dict],
                    gameplay: list[dict], games_per_pair: int = 25,
                    seed: int = 20261116, agent_mode: str = 'tactical',
                    progress: Callable[[int, int], None] | None = None, *,
                    compact: bool = False) -> dict:
    """Compute a technical round robin, with explicit blocked pairs.

    Compact mode retains team/first-player/seat totals and audit counts, but
    not raw rounds or traces. An even game count alternates which deck starts;
    use a multiple of four if balanced physical seats also matter.
    """
    if type(games_per_pair) is not int or not 1 <= games_per_pair <= MAX_GAMES_PER_PAIR:
        raise ValueError(f'Partidas por confronto devem ser 1–{MAX_GAMES_PER_PAIR}')
    if compact and (games_per_pair < 2 or games_per_pair % 2):
        raise ValueError('A matriz compacta requer pelo menos 2 partidas e um número par por confronto')
    if type(seed) is not int or seed < 0:
        raise ValueError('Semente deve ser um inteiro não negativo')
    if agent_mode not in MODE_AGENTS:
        raise ValueError('Política de IA inválida')
    plan = build_matrix_plan(presets, core, gameplay)
    budget = MAX_COMPACT_MATRIX_GAMES if compact else MAX_TOTAL_MATRIX_GAMES
    if plan['ready_pairs'] * games_per_pair > budget:
        raise ValueError('Excesso de partidas na matriz')
    line_map = evolution_line_map(gameplay) if plan['ready_pairs'] else {}
    cache, compile_errors = {}, {}
    if compact and plan['ready_pairs']:
        verify_engine_compatibility()
        cache, compile_errors = _prepare_compact_decks(presets, plan, gameplay)
    total = plan['ready_pairs'] * games_per_pair
    completed_before = last_update = 0
    update_every = max(games_per_pair, (total + 199)//200)
    slugs = list(REGISTERED_DECKS) + sorted(slug for slug in presets if slug not in REGISTERED_DECKS)
    positions = {slug:idx for idx,slug in enumerate(slugs)}
    results = []
    for pair in plan['pairs']:
        if pair['status'] != 'ready':
            results.append({**pair, 'completed':0, 'failed':0,
                            'outcomes':None, 'score_left_pct':None,
                            'score_right_pct':None})
            continue
        i = positions[pair['left_slug']]
        j = positions[pair['right_slug']]
        # Preserve established replay offsets. Blocking an earlier pair
        # never changes this pair's offset.
        slot = matrix_pair_slot(i, j)
        pair_seed = seed + slot * (MAX_GAMES_PER_PAIR + 1)
        left = presets[pair['left_slug']]
        right = presets[pair['right_slug']]
        try:
            if compact:
                for slug in (pair['left_slug'], pair['right_slug']):
                    if slug in compile_errors:
                        raise compile_errors[slug].with_traceback(None)
                batch = _run_compact_pair(cache[pair['left_slug']], cache[pair['right_slug']],
                                          line_map, games_per_pair, pair_seed, MODE_AGENTS[agent_mode])
            else:
                batch = run_technical_batch(
                    load_compiled_deck(left, gameplay),
                    load_compiled_deck(right, gameplay),
                    energy_left=tuple(left['energy_types']),
                    energy_right=tuple(right['energy_types']),
                    line_map=line_map, games=games_per_pair, seed=pair_seed,
                    agent_mode=agent_mode, keep_replay=False,
                    left_payload=left, right_payload=right,
                    progress=(lambda n, _target, previous=completed_before:
                              progress(previous+n,total)) if progress else None)
            n = batch['completed']
            outcomes = batch['outcomes']
            complete = (n == games_per_pair and batch['failed']==0)
            results.append({**pair, 'status':'completed' if complete else 'partial',
                            'seed':pair_seed, 'completed':n,
                            'failed':batch['failed'], 'errors':batch['errors'],
                            'outcomes':outcomes,
                            'score_left_pct':round(100*(outcomes['left']+0.5*outcomes['draw'])/n,2)
                            if complete else None,
                            'score_right_pct':round(100*(outcomes['right']+0.5*outcomes['draw'])/n,2)
                            if complete else None,
                            'first_player_splits':batch['first_player_splits'],
                            'seating_splits':batch['seating_splits'],
                            'average_half_turns':batch['average_half_turns'],
                            'checked_actions':batch['checked_actions'],
                            **({} if compact else {'rounds':batch['rounds']})})
        except (RuleError, UnsupportedEffect, ValueError, IndexError,
                AssertionError, TypeError, AttributeError, RuntimeError) as exc:
            results.append({**pair, 'status':'error', 'seed':pair_seed,
                            'completed':0, 'failed':1, 'outcomes':None,
                            'score_left_pct':None, 'score_right_pct':None,
                            'errors':[{'type':type(exc).__name__,
                                       'message':str(exc)[:500]}]})
        completed_before += games_per_pair
        if progress and (not compact or completed_before == total or completed_before-last_update >= update_every):
            progress(completed_before, total)
            last_update = completed_before
    summary = summarize_matrix(plan, results)
    return {
        'kind':'technical_meta_matrix', 'version':'0.9.14',
        'validated_competitive':False,
        'disclaimer':('Resultados de IA heurística em motor parcial, com mesmo peso por adversário; '
                      'não são probabilidades reais do metagame nem ranking oficial.'),
        'agent_mode':agent_mode, 'seed':seed, 'compact':bool(compact),
        'games_per_pair':games_per_pair, 'plan':plan,
        'pairs':results, 'summary':summary,
        'completed':sum(p['completed'] for p in results),
        'failed':sum(p.get('failed',0) for p in results),
    }
