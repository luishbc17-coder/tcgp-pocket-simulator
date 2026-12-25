"""Fail-closed engine eligibility audit for registered deck matchups.

Requires a local gameplay JSON snapshot. No download or synthetic substitutions.
"""
import json
from pathlib import Path
from battle_engine import validate_deck
from gameplay_catalog import compile_deck
from tools.registered_deck_cohorts import matchup_manifest


def audit_registered_decks(gameplay, limit=12, diverse=False):
    if not isinstance(gameplay, list) or not gameplay:
        raise ValueError("A nonempty gameplay card snapshot is required")
    manifest = matchup_manifest(limit, diverse=diverse)
    compiled = {}
    for slug, deck in manifest["decks"].items():
        cards, errors = compile_deck(deck["cards"], gameplay)
        if not errors:
            try:
                validate_deck(cards, tuple(deck["energy_types"]))
            except Exception as exc:
                errors.append(f"{type(exc).__name__}: {exc}")
        compiled[slug] = {"eligible": not errors,
                          "errors": errors, "signature": deck["signature"]}
    matchups = []
    for matchup in manifest["matchups"]:
        a, b = matchup["left"], matchup["right"]
        matchups.append({**matchup,
                         "status": ("eligible_for_technical_simulation"
                                    if compiled[a]["eligible"] and compiled[b]["eligible"]
                                    else "blocked_by_engine_validation")})
    return {"kind": "registered_deck_compilation_audit",
            "decks": compiled, "matchups": matchups,
            "games_played": 0, "competitive_gain_proven": False}


def audit_file(path, limit=12):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Gameplay snapshot must be a JSON list")
    return audit_registered_decks(raw, limit)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("gameplay_snapshot", help="Local gameplay JSON snapshot")
    parser.add_argument("--limit", type=int, default=12)
    args = parser.parse_args()
    result = audit_file(args.gameplay_snapshot, args.limit)
    out = Path("reports/registered_deck_compilation_audit.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"eligible_decks": sum(v["eligible"] for v in result["decks"].values()),
                      "total_decks": len(result["decks"]),
                      "eligible_matchups": sum(x["status"] == "eligible_for_technical_simulation"
                                              for x in result["matchups"])}))
