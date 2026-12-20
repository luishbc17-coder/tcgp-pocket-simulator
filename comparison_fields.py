"""Scope against the registered decks and a pinned C1 Standard Limitless ranking.

The ranked field is a reproducible snapshot by usage count, not live data,
the app's own ranking, or a measure of strength. Identical gameplay lists
and reversed display orders do not create additional Top 50 matchups.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
import re
import unicodedata
from urllib.parse import urlsplit

SOURCE_URL = "https://play.limitlesstcg.com/decks?game=POCKET&format=standard&set=C1"
SOURCE_DATE = "2026-12-20"
SOURCE_POPULATION = {"tournaments": 145, "players": 14540, "matches_or_games": 45022}

# (Limitless slug, exact published label, number of players, published share %).
# Order is explicitly the provider's Standard C1 table with Combine turned off.
_TOP50_ROWS = (
    ('mega-charizard-y-ex-b1a-entei-ex-a4a', 'Mega Charizard Y ex Entei ex', 1868, 12.85),
    ('hoopa-ex-b4-mega-absol-ex-b1', 'Hoopa ex Mega Absol ex', 1086, 7.47),
    ('suicune-ex-a4a-baxcalibur-b2a', 'Suicune ex Baxcalibur', 1082, 7.44),
    ('mega-altaria-ex-b1-espeon-b3a', 'Mega Altaria ex Espeon', 827, 5.69),
    ('magnezone-b1a-miraidon-ex-b3a', 'Magnezone Miraidon ex', 758, 5.21),
    ('mega-altaria-ex-b1-greninja-a1', 'Mega Altaria ex Greninja', 751, 5.17),
    ('vespiquen-ex-b4-shuckle-ex-a4', 'Vespiquen ex Shuckle ex', 736, 5.06),
    ('mega-lucario-ex-b3-lucario-a2', 'Mega Lucario ex Lucario', 726, 4.99),
    ('umbreon-c1-hydreigon-b1', 'Umbreon Hydreigon', 643, 4.42),
    ('mega-greninja-ex-c1-greninja-ex-b1', 'Mega Greninja ex Greninja ex', 504, 3.47),
    ('giratina-ex-c1-dragonair-b4', 'Giratina ex Dragonair', 421, 2.9),
    ('hydreigon-mega-absol-ex-b1', 'Hydreigon Mega Absol ex', 408, 2.81),
    ('mega-manectric-ex-b2b-heliolisk-b4', 'Mega Manectric ex Heliolisk', 382, 2.63),
    ('greninja-ex-b1-mega-greninja-ex-c1', 'Greninja ex Mega Greninja ex', 377, 2.59),
    ('entei-ex-a4a-charizard-c1', 'Entei ex Charizard', 310, 2.13),
    ('mega-sceptile-ex-b3-greninja-a1', 'Mega Sceptile ex Greninja', 299, 2.06),
    ('mega-mewtwo-x-ex-mew-ex-c1', 'Mega Mewtwo X ex Mew ex', 286, 1.97),
    ('dedenne-ex-b3b-indeedee-ex-b1', 'Dedenne ex Indeedee ex', 274, 1.88),
    ('mega-mewtwo-x-ex-c1-mega-diancie-ex-b3b', 'Mega Mewtwo X ex Mega Diancie ex', 249, 1.71),
    ('hoopa-ex-b4-mega-sableye-ex-b3b', 'Hoopa ex Mega Sableye ex', 207, 1.42),
    ('pikachu-ex-pawmot-c1', 'Pikachu ex Pawmot', 205, 1.41),
    ('mega-greninja-ex-c1-suicune-ex-a4a', 'Mega Greninja ex Suicune ex', 201, 1.38),
    ('chien-pao-ex-baxcalibur-b2a', 'Chien-Pao ex Baxcalibur', 199, 1.37),
    ('lopunny-raboot-c1', 'Lopunny Raboot', 184, 1.27),
    ('umbreon-c1-mega-sableye-ex-b3b', 'Umbreon Mega Sableye ex', 164, 1.13),
    ('miraidon-ex-b3a-magnezone-b1a', 'Miraidon ex Magnezone', 160, 1.1),
    ('umbreon-c1-mega-absol-ex-b1', 'Umbreon Mega Absol ex', 146, 1.0),
    ('dragonair-mega-rayquaza-ex-b4', 'Dragonair Mega Rayquaza ex', 143, 0.98),
    ('mega-skarmory-ex-c1-mantyke-a4a', 'Mega Skarmory ex Mantyke', 126, 0.87),
    ('butterfree-b3b-mega-sceptile-ex-b3', 'Butterfree Mega Sceptile ex', 104, 0.72),
    ('pidgeot-umbreon-c1', 'Pidgeot Umbreon', 98, 0.67),
    ('hydreigon-b1-mega-sableye-ex-b3b', 'Hydreigon Mega Sableye ex', 97, 0.67),
    ('mega-diancie-ex-carbink-b3b', 'Mega Diancie ex Carbink', 88, 0.61),
    ('mega-greninja-ex-c1-greninja-a1', 'Mega Greninja ex Greninja', 85, 0.58),
    ('alolan-exeggutor-ex-ribombee-c1', 'Alolan Exeggutor ex Ribombee', 84, 0.58),
    ('mega-tyranitar-ex-c1', 'Mega Tyranitar ex', 82, 0.56),
    ('milotic-ex-b3b-eevee-ex-a3b', 'Milotic ex Eevee ex', 81, 0.56),
    ('umbreon-ex-a4-umbreon-c1', 'Umbreon ex Umbreon', 76, 0.52),
    ('mega-tyranitar-ex-c1-chingling-b1', 'Mega Tyranitar ex Chingling', 73, 0.5),
    ('azumarill-lopunny-c1', 'Azumarill Lopunny', 69, 0.47),
    ('hoopa-ex-b4-greninja-a1', 'Hoopa ex Greninja', 68, 0.47),
    ('mega-dragonite-ex-c1-dragonite-a1', 'Mega Dragonite ex Dragonite', 66, 0.45),
    ('greninja-a1-mega-mewtwo-x-ex-c1', 'Greninja Mega Mewtwo X ex', 64, 0.44),
    ('raikou-ex-a4a-pawmot-c1', 'Raikou ex Pawmot', 63, 0.43),
    ('giratina-ex-a2b-darkrai-ex-a2', 'Giratina ex Darkrai ex', 57, 0.39),
    ('mega-blaziken-ex-b1', 'Mega Blaziken ex', 57, 0.39),
    ('mega-venusaur-ex-b1a-venusaur-c1', 'Mega Venusaur ex Venusaur', 57, 0.39),
    ('greninja-ex-b1-suicune-ex-a4a', 'Greninja ex Suicune ex', 51, 0.35),
    ('mega-sharpedo-ex-b4-chien-pao-ex-b2a', 'Mega Sharpedo ex Chien-Pao ex', 47, 0.32),
    ('entei-ex-a4a', 'Entei ex', 47, 0.32),
)

# Limitless exposes these same card pairs under both display orders in this
# snapshot. Keep each rank for disclosure, schedule only their first match.
_REVERSED_VARIANTS = {
    "greninja-ex-b1-mega-greninja-ex-c1": "mega-greninja-ex-c1-greninja-ex-b1",
    "miraidon-ex-b3a-magnezone-b1a": "magnezone-b1a-miraidon-ex-b3a",
}


def default_top50_snapshot() -> dict:
    """Fresh copy suitable for a report or deterministic rerun."""
    return {
        "source_url": SOURCE_URL,
        "observed_on": SOURCE_DATE,
        "population": dict(SOURCE_POPULATION),
        "archetypes": [
            {"rank": rank, "key": key, "name": name, "count": count, "share_pct": share,
             "group_key": _REVERSED_VARIANTS.get(key, key)}
            for rank, (key, name, count, share) in enumerate(_TOP50_ROWS, 1)
        ],
    }


def _name_key(text: str) -> str:
    # Typography-only changes: no dropping ex, Mega, or partner Pokémon.
    without_accents = unicodedata.normalize("NFKD", text.casefold())
    return re.sub(r"[^a-z0-9]", "", without_accents)


def _name_matches(reference: str, preset_name: str) -> bool:
    # A middot denotes library release/experiment metadata, not a partner.
    pieces = preset_name.split(" · ", 1)[0].split(" / ")
    wanted = _name_key(reference)
    if not wanted:
        return False
    return (wanted == _name_key(" ".join(pieces))
            or len(pieces) == 2 and wanted == _name_key(" ".join(reversed(pieces))))


def _identity(deck: Mapping):
    """Actual raw card counts and unordered selected Energy types."""
    cards = deck.get("cards")
    energy = deck.get("energy_types")
    if (not isinstance(cards, Mapping) or not cards or not isinstance(energy, (list, tuple)) or not energy
            or any(not isinstance(cid, str) or type(count) is not int for cid, count in cards.items())
            or any(not isinstance(kind, str) for kind in energy)):
        return None
    return tuple(sorted(cards.items())), tuple(sorted(kind.casefold() for kind in energy))


def _ranked_candidate(row, slug, preset):
    source = urlsplit(str(preset.get("source") or ""))
    exact_external_slug = source.path.strip("/").split("/")[-1] == row["key"]
    name_matches = _name_matches(row["name"], str(preset.get("name") or slug))
    if not name_matches:
        return None
    # Require the exact full archetype name; never substring or a shared
    # main Pokémon. Prefer a proven playable or unblocked
    # representative, then the exact source slug and original tournament lists.
    known_blocked = bool(preset.get("simulation_blocked_reason"))
    release_tested = preset.get("release_stage") == "technical_tested"
    tournament = source.netloc == "play.limitlesstcg.com" and "/tournament/" in source.path
    return (not known_blocked, release_tested, exact_external_slug, tournament)


def resolve_comparison_field(mode: str, presets: Mapping[str, Mapping], *,
                             manual_slugs: Iterable[str] = (), snapshot: Mapping | None = None) -> dict:
    """Return selected game candidates plus explicit scope exclusions.

    `slugs` include registered candidates with known blockers so normal
    compatibility plans can surface their reasons. `runnable_slugs` excludes
    those *known* flags, not live catalog/engine vetoes. Full and manual keep
    intentionally selected variant entries and report list-signature groups
    separately. Nothing silently expands an empty manual selection.
    """
    if mode not in {"all", "manual", "top50"}:
        raise ValueError("Campo inválido: use all, manual ou top50.")
    if mode == "manual" and isinstance(manual_slugs, str):
        raise ValueError("Seleção manual deve conter uma coleção de identificadores.")

    selected: list[str] = []
    entries: list[dict] = []
    source_url = source_date = population = None
    ranked_count = 0

    def add_registered(slug: str, **details):
        deck = presets[slug]
        reason = deck.get("simulation_blocked_reason")
        selected.append(slug)
        entries.append({
            "slug": slug, "name": deck.get("name", slug),
            "status": "blocked" if reason else "registered",
            "reason": reason or None, **details,
        })

    if mode in {"all", "manual"}:
        scope = presets if mode == "all" else dict.fromkeys(manual_slugs)
        for slug in scope:
            if slug in presets:
                add_registered(slug)
            else:
                entries.append({"slug": None, "key": slug, "name": slug, "status": "unmatched",
                                "reason": "A lista selecionada não está mais cadastrada."})
    else:
        snap = default_top50_snapshot() if snapshot is None else snapshot
        source_url = snap.get("source_url")
        source_date = snap.get("observed_on")
        population = dict(snap.get("population") or {})
        rows = tuple(snap.get("archetypes", ()))[:50]
        ranked_count = len(rows)
        group_owner: dict[str, tuple[int, str]] = {}
        signature_owner = {}
        slug_owner = {}
        for position, row in enumerate(rows, 1):
            ref = {
                "rank": row.get("rank", position), "key": row["key"], "archetype": row["name"],
                "count": row.get("count"), "share_pct": row.get("share_pct"),
            }
            group = row.get("group_key", row["key"])
            match = group_owner.get(group)
            if match is None:
                choices = [(quality, slug) for slug, preset in presets.items()
                           if (quality := _ranked_candidate(row, slug, preset)) is not None]
                if not choices:
                    entries.append({**ref, "slug": None, "name": row["name"], "status": "unmatched",
                                    "reason": "Nenhuma lista cadastrada corresponde a este arquétipo exato."})
                    continue
                _, slug = max(choices, key=lambda choice: choice[0])
                signature = _identity(presets[slug])
                match = slug_owner.get(slug) or signature_owner.get(signature)
            if match is not None:
                first_rank, slug = match
                entries.append({**ref, "slug": slug, "name": presets[slug].get("name", slug),
                                "status": "duplicate", "duplicate_of": first_rank,
                                "reason": f"Já representado pela posição {first_rank}."})
                continue
            add_registered(slug, **ref)
            representative = (ref["rank"], slug)
            group_owner[group] = representative
            slug_owner[slug] = representative
            if signature is not None:
                signature_owner[signature] = representative

    payload_groups = defaultdict(list)
    no_fingerprint = 0
    for slug in selected:
        identity = _identity(presets[slug])
        if identity is None:
            no_fingerprint += 1
        else:
            payload_groups[identity].append(slug)

    def status_rows(status):
        return tuple(row for row in entries if row["status"] == status)

    return {
        "mode": mode, "slugs": tuple(selected), "entries": tuple(entries),
        "runnable_slugs": tuple(row["slug"] for row in status_rows("registered")),
        "blocked": status_rows("blocked"), "unmatched": status_rows("unmatched"),
        "duplicate_ranks": status_rows("duplicate"),
        "identical_lists": tuple(tuple(slugs) for slugs in payload_groups.values() if len(slugs) > 1),
        "unique_list_count": len(payload_groups) + no_fingerprint,
        "source_url": source_url, "source_date": source_date, "population": population,
        "ranked_count": ranked_count, "registered_count": len(selected),
    }
