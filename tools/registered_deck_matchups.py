"""Technical matchups using registered decks, never synthetic substitutions.

A real gameplay snapshot is required; unsupported cards block a matchup.
These are engine-prototype results, not certified competitive win rates.
"""
import json
from pathlib import Path
from gameplay_catalog import compile_deck
from batch_runner import run_technical_batch
from tools.registered_deck_compilation import audit_registered_decks
from tools.registered_deck_cohorts import eligible_decks


def run_registered_matchups(gameplay, limit=3, games=32):
    if type(games) is not int or not 1 <= games <= 1000:
        raise ValueError("games must be 1..1000")
    audit = audit_registered_decks(gameplay, limit=limit)
    decks = eligible_decks()
    results = []
    for matchup in audit["matchups"]:
        left, right = matchup["left"], matchup["right"]
        record = {"left": left, "right": right,
                  "left_signature": matchup["left_signature"],
                  "right_signature": matchup["right_signature"],
                  "status": matchup["status"]}
        if matchup["status"] == "eligible_for_technical_simulation":
            a, errors_a = compile_deck(decks[left]["cards"], gameplay)
            b, errors_b = compile_deck(decks[right]["cards"], gameplay)
            if errors_a or errors_b:
                raise AssertionError("Eligibility changed between audit and execution")
            record["development"] = run_technical_batch(
                a, b, energy_left=tuple(decks[left]["energy_types"]),
                energy_right=tuple(decks[right]["energy_types"]),
                left_payload=decks[left], right_payload=decks[right],
                games=games, seed=matchup["seed_development"],
                keep_replay=False, collect_details=False)
            record["reserved"] = run_technical_batch(
                a, b, energy_left=tuple(decks[left]["energy_types"]),
                energy_right=tuple(decks[right]["energy_types"]),
                left_payload=decks[left], right_payload=decks[right],
                games=games, seed=matchup["seed_reserved"],
                keep_replay=False, collect_details=False)
            record["status"] = ("completed_technical_comparison"
                                if record["development"]["completed"] == games
                                and record["reserved"]["completed"] == games
                                else "incomplete_technical_comparison")
        results.append(record)
    return {"kind": "registered_deck_technical_matchups",
            "matchups": results, "games_per_cohort": games,
            "competitive_gain_proven": False,
            "experimental_ai_evaluated": False,
            "limitations": ["both sides use baseline RuleAgent",
                            "partial engine, not verified metagame",
                            "no experimental AI comparison yet"]}


def run_file(path, limit=3, games=32):
    gameplay = json.loads(Path(path).read_text(encoding="utf-8"))
    return run_registered_matchups(gameplay, limit=limit, games=games)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("gameplay_snapshot")
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--games", type=int, default=32)
    args = parser.parse_args()
    result = run_file(args.gameplay_snapshot, args.limit, args.games)
    out = Path("reports/registered_deck_technical_matchups.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"matchups": len(result["matchups"]),
                      "completed": sum(m["status"] == "completed_technical_comparison"
                                       for m in result["matchups"])}))
