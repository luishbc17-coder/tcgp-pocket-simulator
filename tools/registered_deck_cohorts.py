"""Deterministic, auditable matchup plan from actual registered deck lists.

This is a manifest only: technical_tested is NOT proof of engine completeness.
Deck compilation and gameplay validation must succeed before a matchup can run.
"""
from itertools import combinations
from deck_identity import describe_selection
from meta_decks import DECKS


def eligible_decks():
    selected = {}
    for slug, deck in sorted(DECKS.items()):
        if deck.get("release_stage") != "technical_tested":
            continue
        payload = {"name": deck["name"], "cards": deck["cards"],
                   "energy_types": deck["energy_types"]}
        identity = describe_selection(payload)
        if identity["card_count"] != 20:
            raise ValueError(f"Registered deck {slug} does not have 20 cards")
        selected[slug] = {
            "slug": slug, "name": identity["name"],
            "signature": identity["signature"],
            "energy_types": identity["energy_types"],
            "cards": identity["cards"],
            "source": deck.get("source"),
            "source_checked": deck.get("source_checked"),
            "release_stage": deck["release_stage"],
        }
    return selected


def matchup_manifest(limit=12, diverse=False):
    if not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer")
    decks = eligible_decks()
    pairs = []
    if diverse:
        slugs = list(decks)
        # Spread both sides across the catalog rather than holding the first deck fixed.
        candidate_pairs = ((slugs[i], slugs[(i + len(slugs) // 2) % len(slugs)])
                           for i in range(min(limit * 3, len(slugs) // 2)))
    else:
        candidate_pairs = combinations(decks, 2)
    for left, right in candidate_pairs:
        a, b = decks[left], decks[right]
        if a["signature"] == b["signature"]:
            continue
        pairs.append({
            "left": left, "right": right,
            "left_signature": a["signature"],
            "right_signature": b["signature"],
            "seed_development": 410000 + len(pairs) * 1000,
            "seed_reserved": 710000 + len(pairs) * 1000,
            "seat_orders": ["left_as_p0", "left_as_p1"],
            "status": "awaiting_compilation_and_engine_validation",
        })
        if len(pairs) >= limit:
            break
    return {"kind": "registered_deck_matchup_manifest", "decks": decks,
            "matchups": pairs, "competitive_gain_proven": False,
            "limitations": ["manifest only; no matches played",
                            "technical_tested does not guarantee complete mechanics",
                            "engine compilation and validation required before running"]}


if __name__ == "__main__":
    import json
    from pathlib import Path
    path = Path("reports/registered_deck_matchup_manifest.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    result = matchup_manifest()
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"registered_decks": len(result["decks"]),
                      "planned_matchups": len(result["matchups"]),
                      "competitive_gain_proven": False}))
