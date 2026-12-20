"""Dated, user-inspectable reference from Play Limitless TCG Pocket.

The historical sample is deliberately NOT a live feed. It is an external
population reference, not an outcome produced by the local battle simulator.
A list's source eligibility is orthogonal to battle-engine compatibility.
"""
from __future__ import annotations
from copy import deepcopy
from datetime import date
from math import sqrt
from typing import Any

REFERENCE_URL = 'https://play.limitlesstcg.com/decks?game=POCKET'
SNAPSHOT = {
    'kind': 'external_metagame_snapshot', 'provider': 'Play Limitless',
    'game': 'POCKET', 'observed_on': '2026-12-20',
    'source_url': REFERENCE_URL, 'scope_note':
    '25 primeiras linhas por frequência, na ordem do Play Limitless. '
    'Variantes separadas conforme a fonte. Os pesos podem se sobrepor '
    'e não indicam jogadores únicos.',
    'population': {'tournaments': 10, 'players': 739, 'matches_or_games': 2074},
    'archetypes': [
        {'slug': 'trainers_final_007_miraidon_ex_magnezone', 'name': 'Miraidon ex / Magnezone', 'count': 96, 'share_pct': 12.99, 'observed_win_pct': 52.03},
        {'slug': 'hydreigon_mega_absol', 'name': 'Hydreigon / Mega Absol ex', 'count': 64, 'share_pct': 8.66, 'observed_win_pct': 55.4},
        {'slug': 'trainers_final_008_suicune_ex_blastoise', 'name': 'Suicune ex / Blastoise', 'count': 56, 'share_pct': 7.58, 'observed_win_pct': 48.29},
        {'slug': 'entei_charizard', 'name': 'Entei ex / Charizard', 'count': 41, 'share_pct': 5.55, 'observed_win_pct': 57.89},
        {'slug': 'mega_lucario_lucario', 'name': 'Mega Lucario ex / Lucario', 'count': 36, 'share_pct': 4.87, 'observed_win_pct': 58.02},
        {'slug': 'magnezone_miraidon', 'name': 'Magnezone / Miraidon ex', 'count': 34, 'share_pct': 4.6, 'observed_win_pct': 47.55},
        {'slug': 'lugia_piplup', 'name': 'Lugia ex / Piplup ex', 'count': 33, 'share_pct': 4.47, 'observed_win_pct': 45.61},
        {'slug': 'altaria_espeon', 'name': 'Mega Altaria ex / Espeon', 'count': 31, 'share_pct': 4.19, 'observed_win_pct': 53.62},
        {'slug': 'mega_diancie_carbink', 'name': 'Mega Diancie ex / Carbink', 'count': 30, 'share_pct': 4.06, 'observed_win_pct': 50.82},
        {'slug': 'dedenne_indeedee', 'name': 'Dedenne ex / Indeedee ex', 'count': 29, 'share_pct': 3.92, 'observed_win_pct': 52.48},
        {'slug': 'charizard_entei', 'name': 'Mega Charizard Y ex / Entei ex', 'count': 28, 'share_pct': 3.79, 'observed_win_pct': 50},
        {'slug': 'vespiquen_shuckle', 'name': 'Vespiquen ex / Shuckle ex', 'count': 23, 'share_pct': 3.11, 'observed_win_pct': 50},
        {'slug': 'altaria_polteageist', 'name': 'Mega Altaria ex / Polteageist', 'count': 23, 'share_pct': 3.11, 'observed_win_pct': 46.02},
        {'slug': 'mega_delphox_greninja', 'name': 'Mega Delphox ex / Greninja', 'count': 21, 'share_pct': 2.84, 'observed_win_pct': 48.61},
        {'slug': 'mega_altaria_greninja', 'name': 'Mega Altaria ex / Greninja', 'count': 18, 'share_pct': 2.44, 'observed_win_pct': 57.58},
        {'slug': 'pikachu_pawmot', 'name': 'Pikachu ex / Pawmot', 'count': 18, 'share_pct': 2.44, 'observed_win_pct': 51.14},
        {'slug': 'dupla_a07_magnezone_ex_magnezone', 'name': 'Magnezone ex / Magnezone', 'count': 15, 'share_pct': 2.03, 'observed_win_pct': 59.15},
        {'slug': 'hoopa_mega_absol', 'name': 'Hoopa ex / Mega Absol ex', 'count': 15, 'share_pct': 2.03, 'observed_win_pct': 52.08},
        {'slug': 'mega_mewtwo_x_mantyke', 'name': 'Mega Mewtwo X ex / Mantyke', 'count': 13, 'share_pct': 1.76, 'observed_win_pct': 57.75},
        {'slug': 'mega_eelektross_eelektross', 'name': 'Mega Eelektross ex / Eelektross', 'count': 12, 'share_pct': 1.62, 'observed_win_pct': 42.86},
        {'slug': 'hoopa_togekiss', 'name': 'Hoopa ex / Togekiss', 'count': 12, 'share_pct': 1.62, 'observed_win_pct': 41.3},
        {'slug': 'mega_manectric_heliolisk', 'name': 'Mega Manectric ex / Heliolisk', 'count': 11, 'share_pct': 1.49, 'observed_win_pct': 57.45},
        {'slug': 'zoroark_mega_absol', 'name': 'Zoroark ex / Mega Absol ex', 'count': 11, 'share_pct': 1.49, 'observed_win_pct': 54.84},
        {'slug': 'umbreon_hydreigon', 'name': 'Umbreon / Hydreigon', 'count': 11, 'share_pct': 1.49, 'observed_win_pct': 41.46},
        {'slug': 'suicune_baxcalibur', 'name': 'Suicune ex / Baxcalibur', 'count': 10, 'share_pct': 1.35, 'observed_win_pct': 46.67},
    ],
}


def default_snapshot() -> dict:
    return deepcopy(SNAPSHOT)


def validate_snapshot(raw: Any) -> dict:
    """Strict schema, bounded size, no inferred matches for unknown slugs."""
    if not isinstance(raw, dict) or raw.get('provider') != 'Play Limitless' or raw.get('game') != 'POCKET':
        raise ValueError('Snapshot deve identificar Play Limitless / POCKET.')
    if raw.get('source_url') != REFERENCE_URL:
        raise ValueError('Fonte do snapshot não corresponde ao endereço oficial configurado.')
    observed_on = raw.get('observed_on')
    try:
        if (not isinstance(observed_on, str) or len(observed_on) != 10
                or date.fromisoformat(observed_on).isoformat() != observed_on):
            raise ValueError('Data da coleta ausente ou inválida.')
    except (TypeError, ValueError) as exc:
        raise ValueError('Data da coleta ausente ou inválida.') from exc
    rows = raw.get('archetypes')
    if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
        raise ValueError('Informe entre 1 e 200 arquétipos.')
    seen = set()
    for r in rows:
        if not isinstance(r, dict):
            raise ValueError('Arquétipo inválido.')
        slug, label, share = r.get('slug'), r.get('name'), r.get('share_pct')
        if not isinstance(slug, str) or not slug or len(slug)>90 or slug in seen:
            raise ValueError('Identificador duplicado ou inválido no snapshot.')
        seen.add(slug)
        if not isinstance(label, str) or not label.strip() or len(label) > 160:
            raise ValueError('Nome do arquétipo inválido.')
        if type(share) not in (float, int) or not (0 <= share <= 100):
            raise ValueError('Participação do arquétipo inválida.')
        for key in ('count', 'observed_win_pct'):
            value = r.get(key)
            if value is None: continue
            if key == 'count' and (type(value) is not int or value < 0):
                raise ValueError('Contagem inválida.')
            if key == 'observed_win_pct' and (type(value) not in (float, int) or not 0 <= value <= 100):
                raise ValueError('Win rate externo inválido.')
    if sum(r['share_pct'] for r in rows) > 100.001:
        raise ValueError('Somatório das participações não pode ultrapassar 100%.')
    return deepcopy(raw)


def evaluate_reference_coverage(results: list[dict], snapshot: dict | None = None) -> dict:
    """Weighted result only for compatible, completed *observed* local games.

    Report explicitly how little of the true external population is covered.
    If there's no coverage, no phantom denominator or 0% win rate is emitted.
    """
    snapshot = validate_snapshot(snapshot or SNAPSHOT)
    by_slug = {r['slug']: r for r in snapshot['archetypes']}
    rows, participating_share = [], 0.0
    seen_results = set()
    eligible_share = 0.0
    weighted_score = 0.0
    variance = 0.0
    for result in results:
        slug = result.get('slug')
        if slug in seen_results:
            raise ValueError('Um mesmo arquétipo não pode ser contado duas vezes.')
        seen_results.add(slug)
        ref = by_slug.get(slug)
        if ref is None:
            continue
        share = float(ref['share_pct'])
        participating_share += share
        n = result.get('completed', 0)
        outcomes = result.get('outcomes')
        valid = (result.get('status') == 'completed' and type(n) is int and n > 0
                 and isinstance(outcomes, dict) and sum(outcomes.get(k, 0) for k in ('left','right','draw')) == n)
        row = {'slug': ref['slug'], 'name': ref['name'], 'share_pct': share,
               'status': result.get('status'), 'completed': n if valid else 0,
               'local_score_pct': None, 'external_archetype_win_pct': ref.get('observed_win_pct')}
        if valid:
            p = (outcomes['left'] + outcomes['draw']/2) / n
            row['local_score_pct'] = round(100*p,2)
            eligible_share += share
            weighted_score += share * p
            # conservative plug-in only; sampling error across matchups isn't independent in practice.
            variance += (share ** 2) * p*(1-p)/n
        rows.append(row)
    if eligible_share:
        mean = weighted_score / eligible_share
        error = 1.96 * sqrt(variance)/eligible_share
        approximate_ci = [round(100 * max(0, mean-error),2),round(100 * min(1,mean+error),2)]
    else:
        mean, approximate_ci = None, None
    sample_share = sum(float(r['share_pct']) for r in snapshot['archetypes'])
    return {'kind': 'partial_limitless_weighted_benchmark',
            'source_url': snapshot['source_url'], 'observed_on': snapshot.get('observed_on'),
            'represented_share_pct': round(sample_share,2),
            'selected_share_pct': round(participating_share,2),
            'completed_share_pct': round(eligible_share,2),
            'missing_or_blocked_share_pct': round(max(0,participating_share-eligible_share),2),
            'external_meta_share_not_simulated_pct': round(max(0,100-eligible_share),2),
            'conditional_score_pct': round(100*mean,2) if mean is not None else None,
            'approximate_95pct_interval': approximate_ci,
            'matchups': rows,
            'warning': ('Os pesos do Limitless podem se sobrepor. Resultado condicionado APENAS aos confrontos concluídos e seus pesos de participação. '
                        'Não representa win rate contra 100% do meta; intervalo aproximado e duelos heurísticos. '
                        'Win rate externo de cada arquétipo NÃO é o win rate do deck testado.')}
