"""Scope against the registered decks and a pinned C2 Standard Limitless ranking.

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

SOURCE_URL = "https://play.limitlesstcg.com/decks?game=POCKET&format=standard&set=C2"
SOURCE_DATE = "2026-12-20"
SOURCE_POPULATION = {"tournaments": 10, "players": 739, "matches_or_games": 2074}

# Published shares overlap for multi-deck events. Preserve them as display values only.
_TOP50_ROWS = (
    ('miraidon-ex-b3a-magnezone-b1a', 'Miraidon ex Magnezone', 96, 12.99),
    ('hydreigon-mega-absol-ex-b1', 'Hydreigon Mega Absol ex', 64, 8.66),
    ('suicune-ex-a4a-blastoise-c1', 'Suicune ex Blastoise', 56, 7.58),
    ('entei-ex-a4a-charizard-c1', 'Entei ex Charizard', 41, 5.55),
    ('mega-lucario-ex-b3-lucario-a2', 'Mega Lucario ex Lucario', 36, 4.87),
    ('magnezone-b1a-miraidon-ex-b3a', 'Magnezone Miraidon ex', 34, 4.6),
    ('lugia-ex-piplup-ex-c2', 'Lugia ex Piplup ex', 33, 4.47),
    ('mega-altaria-ex-b1-espeon-b3a', 'Mega Altaria ex Espeon', 31, 4.19),
    ('mega-diancie-ex-carbink-b3b', 'Mega Diancie ex Carbink', 30, 4.06),
    ('dedenne-ex-b3b-indeedee-ex-b1', 'Dedenne ex Indeedee ex', 29, 3.92),
    ('mega-charizard-y-ex-b1a-entei-ex-a4a', 'Mega Charizard Y ex Entei ex', 28, 3.79),
    ('vespiquen-ex-b4-shuckle-ex-a4', 'Vespiquen ex Shuckle ex', 23, 3.11),
    ('mega-altaria-ex-b1-polteageist-c2', 'Mega Altaria ex Polteageist', 23, 3.11),
    ('mega-delphox-ex-c2-greninja-a1', 'Mega Delphox ex Greninja', 21, 2.84),
    ('mega-altaria-ex-b1-greninja-a1', 'Mega Altaria ex Greninja', 18, 2.44),
    ('pikachu-ex-pawmot-c1', 'Pikachu ex Pawmot', 18, 2.44),
    ('magnezone-ex-b3-magnezone-b1a', 'Magnezone ex Magnezone', 15, 2.03),
    ('hoopa-ex-b4-mega-absol-ex-b1', 'Hoopa ex Mega Absol ex', 15, 2.03),
    ('mega-mewtwo-x-ex-c1-mantyke-a4a', 'Mega Mewtwo X ex Mantyke', 13, 1.76),
    ('mega-eelektross-ex-c2-eelektross-b4', 'Mega Eelektross ex Eelektross', 12, 1.62),
    ('hoopa-ex-b4-togekiss-c2', 'Hoopa ex Togekiss', 12, 1.62),
    ('mega-manectric-ex-b2b-heliolisk-b4', 'Mega Manectric ex Heliolisk', 11, 1.49),
    ('zoroark-ex-b3-mega-absol-ex-b1', 'Zoroark ex Mega Absol ex', 11, 1.49),
    ('umbreon-c1-hydreigon-b1', 'Umbreon Hydreigon', 11, 1.49),
    ('suicune-ex-a4a-baxcalibur-b2a', 'Suicune ex Baxcalibur', 10, 1.35),
    ('mega-mewtwo-x-ex-c1-mega-diancie-ex-b3b', 'Mega Mewtwo X ex Mega Diancie ex', 9, 1.22),
    ('mega-mewtwo-x-ex-c1', 'Mega Mewtwo X ex', 7, 0.95),
    ('mega-greninja-ex-c1-greninja-a1', 'Mega Greninja ex Greninja', 7, 0.95),
    ('dragonair-mega-rayquaza-ex-b4', 'Dragonair Mega Rayquaza ex', 6, 0.81),
    ('magnezone-ex-b3-miraidon-ex-b3a', 'Magnezone ex Miraidon ex', 6, 0.81),
    ('hydreigon-b1-mega-sableye-ex-b3b', 'Hydreigon Mega Sableye ex', 6, 0.81),
    ('mega-sceptile-ex-b3-greninja-a1', 'Mega Sceptile ex Greninja', 6, 0.81),
    ('blastoise-c1-lugia-ex-c2', 'Blastoise Lugia ex', 6, 0.81),
    ('mega-greninja-ex-c1-greninja-ex-b1', 'Mega Greninja ex Greninja ex', 6, 0.81),
    ('mega-rayquaza-ex-dragonair-b4', 'Mega Rayquaza ex Dragonair', 6, 0.81),
    ('mega-starmie-ex-piplup-ex-c2', 'Mega Starmie ex Piplup ex', 6, 0.81),
    ('mega-eelektross-ex-c2-raikou-ex-a4a', 'Mega Eelektross ex Raikou ex', 5, 0.68),
    ('mega-eelektross-ex-c2-pichu-a4', 'Mega Eelektross ex Pichu', 5, 0.68),
    ('mega-kangaskhan-ex-b2-togekiss-c2', 'Mega Kangaskhan ex Togekiss', 5, 0.68),
    ('mega-sharpedo-ex-b4-chien-pao-ex-b2a', 'Mega Sharpedo ex Chien-Pao ex', 4, 0.54),
    ('whiscash-c2-paldean-clodsire-c1', 'Whiscash Paldean Clodsire', 4, 0.54),
    ('milotic-ex-b3b-eevee-ex-a3b', 'Milotic ex Eevee ex', 4, 0.54),
    ('greninja-a1-mega-absol-ex-b1', 'Greninja Mega Absol ex', 4, 0.54),
    ('togekiss-c2-mega-sableye-ex-b3b', 'Togekiss Mega Sableye ex', 4, 0.54),
    ('piplup-ex-togekiss-c2', 'Piplup ex Togekiss', 4, 0.54),
    ('mega-starmie-ex-c2-greninja-a1', 'Mega Starmie ex Greninja', 4, 0.54),
    ('pikachu-ex-c1-togekiss-c2', 'Pikachu ex Togekiss', 4, 0.54),
    ('piplup-ex-lugia-ex-c2', 'Piplup ex Lugia ex', 4, 0.54),
    ('mega-delphox-ex-c2', 'Mega Delphox ex', 4, 0.54),
    ('lugia-ex-pidgeot-c2', 'Lugia ex Pidgeot', 4, 0.54),
)
_REVERSED_VARIANTS = {'magnezone-b1a-miraidon-ex-b3a': 'miraidon-ex-b3a-magnezone-b1a',
 'mega-rayquaza-ex-dragonair-b4': 'dragonair-mega-rayquaza-ex-b4',
 'piplup-ex-lugia-ex-c2': 'lugia-ex-piplup-ex-c2'}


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
    return (not known_blocked, preset.get("limitless_key") == row["key"],
            release_tested, exact_external_slug, tournament)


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
