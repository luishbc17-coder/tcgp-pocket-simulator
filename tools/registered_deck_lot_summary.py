"""Evidence-gated summary for the five-stage registered-deck evaluation batch.

Never promote experimental policy on tests or manifest-only evidence.
"""
import json
from pathlib import Path
from tools.registered_deck_cohorts import matchup_manifest


def summarize_lot(manifest, compilation=None, matchups=None, stability=None):
    planned = len(manifest["matchups"])
    eligible = (sum(m["status"] == "eligible_for_technical_simulation"
                    for m in compilation["matchups"]) if compilation else None)
    completed = (sum(m["status"] == "completed_technical_comparison"
                     for m in matchups["matchups"]) if matchups else 0)
    evaluated = stability["evaluated"] if stability else 0
    if stability and stability.get("experimental_ai_evaluated"):
        raise ValueError("Baseline seed-stability evidence cannot claim experimental AI")
    if matchups and matchups.get("experimental_ai_evaluated"):
        raise ValueError("Technical baseline matchup runner cannot claim experimental AI")
    return {
        "kind": "registered_deck_five_stage_lot_summary",
        "stages": [
            {"stage": 1, "name": "registered deck manifest", "implemented": True},
            {"stage": 2, "name": "engine compilation gate", "implemented": True},
            {"stage": 3, "name": "technical matchup runner", "implemented": True},
            {"stage": 4, "name": "held-out baseline seed stability", "implemented": True},
            {"stage": 5, "name": "evidence-gated lot report", "implemented": True},
        ],
        "planned_matchups": planned,
        "engine_eligible_matchups": eligible,
        "completed_technical_matchups": completed,
        "seed_stability_evaluated": evaluated,
        "experimental_ai_evaluated": False,
        "competitive_gain_proven": False,
        "promote_to_default_ai": False,
        "remaining_gates": [
            "load an actual gameplay snapshot and compile registered decks",
            "execute eligible technical matchups on disjoint seeds",
            "compare baseline versus experimental policy on full games",
            "verify repeated improvement without matchup regressions",
        ],
        "note": "Implemented pipelines and passing tests do not imply games were run.",
    }


if __name__ == "__main__":
    report = summarize_lot(matchup_manifest())
    path = Path("reports/registered_deck_five_stage_lot_summary.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in
                      ("planned_matchups", "completed_technical_matchups",
                       "experimental_ai_evaluated", "promote_to_default_ai")}))
