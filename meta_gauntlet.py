"""One-deck-versus-meta technical gauntlet for TCG Pocket Lab v0.9.3.

A blocked opponent MUST NOT receive a simulated win rate. Do not treat these
technical counts as competitive estimates. Every completed pair is audited by
run_technical_batch, which balances first player and seating.
"""
from __future__ import annotations
from collections import Counter
from threading import Lock
from typing import Callable

from battle_engine import RuleError, UnsupportedEffect
from matchup_compatibility import inspect_deck, load_compiled_deck
from deck_identity import describe_selection, compare_decks
from batch_runner import ComparisonMetrics, MAX_BATCH_GAMES, MODE_AGENTS, run_technical_batch
from gameplay_catalog import evolution_line_map
from limitless_meta import evaluate_reference_coverage

MAX_GAMES_PER_OPPONENT = 250
MAX_TOTAL_GAMES = 3000  # Quick mode: preserve the previous default and cap.
MAX_LONG_SERIES_GAMES = 100_000
LONG_BLOCK_SIZE = 400
# Shared by Streamlit sessions in one server process, never holds deck data.
LONG_SERIES_LOCK = Lock()
OUTCOMES = ('left', 'right', 'draw')


def _combined_match_stats(rows: list[dict]) -> dict:
    metrics = ComparisonMetrics()
    order = {key: Counter() for key in ('left_first', 'right_first')}
    seating = {key: Counter() for key in ('left_as_p0', 'left_as_p1')}
    for row in rows:
        metrics.merge(row.get('comparison_metrics'))
        for key, values in row.get('first_player_splits', {}).items():
            order[key].update(values)
        for key, values in row.get('seating_splits', {}).items():
            seating[key].update(values)
    shaped = lambda counts: {k: counts[k] for k in OUTCOMES}
    return {'comparison_metrics': metrics.report(),
            'first_player_splits': {name: shaped(counts) for name, counts in order.items()},
            'seating_splits': {name: shaped(counts) for name, counts in seating.items()}}


def build_gauntlet_plan(player_payload: dict, opponents: dict[str, dict],
                        core: list[dict], gameplay: list[dict],
                        include_mirror: bool = False) -> dict:
    """Return annotated opponents; no game execution, no invented outcomes."""
    player = inspect_deck(player_payload, core, gameplay)
    player_identity = describe_selection(player_payload, 'Meu deck')
    from meta_decks import DECKS
    player_slug = player_identity.get('recognized_preset')
    player_block = (player_payload.get('simulation_blocked_reason') or
                    DECKS.get(player_slug,{}).get('simulation_blocked_reason',''))
    rows = []
    for slug, deck in opponents.items():
        opponent = inspect_deck(deck, core, gameplay)
        comparison = compare_decks(player_identity, describe_selection(deck, deck.get('name', slug)))
        mirror = comparison['is_mirror']
        reasons = []
        if player_block:
            reasons.append('Seu deck: '+player_block)
        if deck.get('simulation_blocked_reason'):
            reasons.append(deck['simulation_blocked_reason'])
        if not player['technical_demo_ready']:
            reasons.append('Seu deck não está completamente suportado pelo motor')
        if not opponent['technical_demo_ready']:
            reasons.extend(opponent['issues'])
            reasons.extend(f"{card['name']}: {card['reason']}" for card in opponent['cards']
                           if card['status'] == 'bloqueada')
        if mirror and not include_mirror:
            status = 'mirror'
        elif reasons:
            status = 'blocked'
        else:
            status = 'ready'
        rows.append({'slug': slug, 'name': deck.get('name', slug),
                     'status': status, 'mirror': mirror,
                     'supported': opponent['supported'], 'total': opponent['total'],
                     'reasons': reasons[:12], 'signature': describe_selection(deck, slug)['signature']})
    return {'player': player, 'player_signature': player_identity['signature'],
            'opponents': rows,
            'ready': sum(r['status'] == 'ready' for r in rows),
            'blocked': sum(r['status'] == 'blocked' for r in rows),
            'mirrors_skipped': sum(r['status'] == 'mirror' for r in rows)}


def run_meta_gauntlet(player_payload: dict, opponents: dict[str, dict],
                      core: list[dict], gameplay: list[dict],
                      games_per_opponent: int = 100, seed: int = 20261116,
                      agent_mode: str = 'tactical', include_mirror: bool = False,
                      progress: Callable[[int, int], None] | None = None, *,
                      diagnose=False, focus_ids=(), pilot_entry=None) -> dict:
    """Run every allowed opponent and return per-rival results and blockers.

    A fresh compiled deck is loaded for each opponent. Seeds have a
    deterministic, per-opponent offset to avoid replaying identical RNG streams.
    """
    if type(games_per_opponent) is not int or not 1 <= games_per_opponent <= MAX_GAMES_PER_OPPONENT:
        raise ValueError(f'Partidas por adversário devem ser 1–{MAX_GAMES_PER_OPPONENT}')
    if type(seed) is not int or seed < 0:
        raise ValueError('Semente deve ser um inteiro não negativo')
    if agent_mode not in MODE_AGENTS:
        raise ValueError('Política de IA inválida')
    from deck_pilot import factories,describe
    plan = build_gauntlet_plan(player_payload, opponents, core, gameplay, include_mirror)
    runnable = [r for r in plan['opponents'] if r['status'] == 'ready']
    if games_per_opponent * len(runnable) > MAX_TOTAL_GAMES:
        raise ValueError(f'Limite: {MAX_TOTAL_GAMES} partidas realmente executáveis por operação')
    total = len(runnable) * games_per_opponent
    result = []
    totals = Counter()
    rounds_done = 0
    line_map = evolution_line_map(gameplay) if runnable else {}
    for position, row in enumerate(plan['opponents']):
        if row['status'] != 'ready':
            result.append({**row, 'planned': 0, 'attempted': 0, 'completed': 0, 'failed': 0,
                           'not_attempted': 0, 'outcomes': None, 'win_rate': None})
            continue
        deck = opponents[row['slug']]
        # Stable seeds tied to the index in the *full* field, even when
        # other decks become eligible in subsequent versions.
        pair_seed = seed + position * (MAX_GAMES_PER_OPPONENT + 1)
        try:
            report = run_technical_batch(
                load_compiled_deck(player_payload, gameplay),
                load_compiled_deck(deck, gameplay),
                energy_left=tuple(player_payload['energy_types']),
                energy_right=tuple(deck['energy_types']),
                line_map=line_map, games=games_per_opponent, seed=pair_seed,
                agent_mode=agent_mode, keep_replay=False,
                diagnose=diagnose, focus_ids=focus_ids,agent_factories=factories(pilot_entry),
                left_payload=player_payload, right_payload=deck,
                progress=(lambda n, _expected, previous=rounds_done:
                          progress(previous+n, total)) if progress else None)
            completed = report['completed']
            if completed < games_per_opponent or report['failed']:
                state = 'partial'
            else:
                state = 'completed'
            totals.update(report['outcomes'])
            result.append({**row, 'status': state,
                           'seed': pair_seed, 'planned': games_per_opponent, 'attempted': report['attempted'],
                           'not_attempted': report['not_attempted'], 'completed': completed,
                           'comparison_metrics': report['comparison_metrics'],
                           'match_diagnostics': report.get('match_diagnostics'),'pilot_counts':report.get('pilot_counts',{}),
                           'failed': report['failed'], 'errors': report['errors'],
                           'outcomes': report['outcomes'],
                           'win_rate': round(100 * report['outcomes']['left'] / completed, 2)
                           if completed else None,
                           'first_player_splits': report['first_player_splits'],
                           'seating_splits': report['seating_splits'],
                           'average_half_turns': report['average_half_turns'],
                           'checked_actions': report['checked_actions'],
                           'rounds': report['rounds']})
        except (RuleError, UnsupportedEffect, ValueError, TypeError, IndexError) as exc:
            result.append({**row, 'status': 'error', 'planned': games_per_opponent, 'attempted': 0,
                           'not_attempted': games_per_opponent, 'completed': 0,
                           'failed': 0, 'outcomes': None, 'win_rate': None,
                           'errors': [{'type': type(exc).__name__, 'message': str(exc)}]})
        rounds_done += games_per_opponent
        if progress:
            progress(rounds_done, total)
    completed = sum(row['completed'] for row in result)
    return {
        'kind': 'technical_meta_gauntlet', 'version': '0.9.16',
        'limitless_reference': evaluate_reference_coverage(result),
        'validated_competitive': False,
        'disclaimer': ('Dados técnicos de políticas heurísticas e efeitos parciais, '
                       'não probabilidades reais de vitória no metagame.'),
        'player': player_payload, 'agent_mode': agent_mode,'pilot_policy':describe(pilot_entry),
        'seed': seed, 'games_per_opponent': games_per_opponent,
        'plan': plan, 'results': result,
        'configured': total, 'attempted': sum(row['attempted'] for row in result),
        'not_attempted': sum(row['not_attempted'] for row in result), 'completed': completed,
        'engine_error_pairs': sum(row['status'] == 'error' for row in result),
        'failed': sum(row.get('failed', 0) for row in result),
        **_combined_match_stats(result),
        'ready_pairs': len(runnable),
        'outcomes': {key: totals[key] for key in ('left','right','draw')},
        'overall_win_rate': round(100 * totals['left']/completed, 2) if completed else None,
        'overall_rate_note': ('Média ponderada somente dos confrontos executados; '
                              'não é uma taxa contra todo o meta.'),
    }


def allocate_long_series(plan: dict, total_games: int) -> dict[str, int]:
    """Split an exact total among compatible opponents only, at most one apart."""
    if type(total_games) is not int or not 1 <= total_games <= MAX_LONG_SERIES_GAMES:
        raise ValueError(f'Total da série deve ser de 1 a {MAX_LONG_SERIES_GAMES:,} partidas')
    ready = [r['slug'] for r in plan['opponents'] if r['status'] == 'ready']
    if not ready:
        raise ValueError('A série longa precisa de pelo menos um adversário compatível')
    if len(ready) > total_games:
        raise ValueError('Escolha pelo menos uma partida por adversário compatível')
    q, rem = divmod(total_games, len(ready))
    return {slug: q + (i < rem) for i, slug in enumerate(ready)}


def _compact_pair(left, right, left_payload, right_payload, line_map, *, target_games,
                  pair_seed, agent_mode, progress):
    outcomes = Counter()
    orders = {key: Counter() for key in ('left_first','right_first')}
    seats = {key: Counter() for key in ('left_as_p0','left_as_p1')}
    completed = attempted = failed = actions = half_turns = 0
    errors = []
    metrics = ComparisonMetrics()
    block_size = min(LONG_BLOCK_SIZE, MAX_BATCH_GAMES)
    for start in range(0, target_games, block_size):
        size = min(target_games - start, block_size)
        report = run_technical_batch(
            left, right, tuple(left_payload['energy_types']), tuple(right_payload['energy_types']),
            line_map=line_map, games=size, seed=pair_seed, round_offset=start,
            agent_mode=agent_mode, keep_replay=False, collect_details=False,
            left_payload=left_payload, right_payload=right_payload,
            progress=(lambda done, _, offset=start: progress(offset+done)) if progress else None)
        outcomes.update(report['outcomes'])
        for key, values in report['first_player_splits'].items():
            orders[key].update(values)
        for key, values in report['seating_splits'].items():
            seats[key].update(values)
        metrics.merge(report['comparison_metrics'])
        attempted += report['attempted']
        completed += report['completed']
        failed += report['failed']
        errors.extend(report['errors'][:max(0, 10-len(errors))])
        actions += report['checked_actions']
        half_turns += report['total_half_turns']
        if report['aborted_early'] or failed >= 10:
            break  # Do not repeat a broken matchup 100k times.
    shaped = lambda counter: {key: counter[key] for key in OUTCOMES}
    return {
        'status': 'completed' if completed == target_games else 'partial',
        'seed': pair_seed, 'planned': target_games, 'attempted': attempted,
        'completed': completed, 'failed': failed, 'errors': errors,
        'not_attempted': target_games - attempted,
        'outcomes': shaped(outcomes),
        'win_rate': round(100 * outcomes['left'] / completed, 2) if completed else None,
        'first_player_splits': {k: shaped(v) for k, v in orders.items()},
        'seating_splits': {k: shaped(v) for k, v in seats.items()},
        'average_half_turns': round(half_turns/completed, 3) if completed else None,
        'checked_actions': actions, 'comparison_metrics': metrics.report(),
    }


def run_long_gauntlet(player_payload: dict, opponents: dict[str, dict],
                      core: list[dict], gameplay: list[dict], *,
                      total_games: int = MAX_LONG_SERIES_GAMES, seed: int = 20261116,
                      agent_mode: str = 'strategic', include_mirror: bool = False,
                      progress: Callable[[int, int], None] | None = None) -> dict:
    """Audited, bounded-memory series with an exact total across ready pairs.

    First-player/seat schedules continue across blocks. A fixed seed stride of
    100,000 per original field position, plus the zero-based game index, makes
    exact games reproducible without keeping 100,000 individual log records.
    The reference/bookkeeping rates retain the old ready-only semantics.
    """
    if type(seed) is not int or seed < 0:
        raise ValueError('Semente deve ser um inteiro não negativo')
    if agent_mode not in MODE_AGENTS:
        raise ValueError('Política de IA inválida')
    plan = build_gauntlet_plan(player_payload, opponents, core, gameplay, include_mirror)
    allocations = allocate_long_series(plan, total_games)
    compiled_left = load_compiled_deck(player_payload, gameplay)
    line_map = evolution_line_map(gameplay)
    result, totals = [], Counter()
    processed = 0
    for position, row in enumerate(plan['opponents']):
        target = allocations.get(row['slug'], 0)
        if not target:
            result.append({**row, 'planned': 0, 'attempted': 0, 'completed': 0,
                           'failed': 0, 'not_attempted': 0, 'outcomes': None, 'win_rate': None})
            continue
        rival = opponents[row['slug']]
        pair_seed = seed + position * MAX_LONG_SERIES_GAMES
        try:
            resolved = _compact_pair(compiled_left, load_compiled_deck(rival, gameplay),
                player_payload, rival, line_map, target_games=target, pair_seed=pair_seed,
                agent_mode=agent_mode,
                progress=(lambda n, previous=processed: progress(previous+n, total_games)) if progress else None)
        except (RuleError, UnsupportedEffect, ValueError, TypeError, IndexError) as exc:
            resolved = {'status': 'error', 'seed': pair_seed, 'planned': target,
                        'attempted': 0, 'completed': 0, 'failed': 0, 'not_attempted': target,
                        'outcomes': None, 'win_rate': None,
                        'errors': [{'type': type(exc).__name__, 'message': str(exc)}]}
        if resolved['outcomes'] is not None:
            totals.update(resolved['outcomes'])
        result.append({**row, **resolved})
        processed += target
        if progress:
            progress(processed, total_games)
    completed = sum(row['completed'] for row in result)
    failed = sum(row['failed'] for row in result)
    return {
        'kind': 'technical_meta_gauntlet', 'version': '0.9.15',
        'format': 'long_aggregate', 'round_detail_saved': False,
        'player': player_payload, 'agent_mode': agent_mode, 'seed': seed,
        'plan': plan, 'results': result, 'ready_pairs': len(allocations),
        'configured': total_games, 'attempted': completed + failed, 'completed': completed, 'failed': failed,
        **_combined_match_stats(result),
        'not_attempted': total_games - completed - failed,
        'engine_error_pairs': sum(row['status']=='error' for row in result),
        'outcomes': {key: totals[key] for key in OUTCOMES},
        'overall_win_rate': round(100*totals['left']/completed, 2) if completed else None,
        'overall_rate_note': ('Taxa ponderada somente das partidas concluídas; '
                              'não é uma taxa contra todo o meta.'),
        'validated_competitive': False,
        'disclaimer': 'Resultados técnicos das IAs do simulador, não probabilidades reais do Pocket.',
        'limitless_reference': evaluate_reference_coverage(result),
    }
