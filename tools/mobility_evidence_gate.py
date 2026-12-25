"""Strict gate for interpreting experimental mobility evidence.

This does not promote a policy. Retrospective preference accuracy is not a
substitute for prospective full-game paired wins on reserved decks/seeds.
"""


def assess_evidence(diagnostics, *, prospective=None):
    if not diagnostics:
        raise ValueError("No reserved diagnostics")
    for item in diagnostics:
        if item.get("cohort") not in ("reserved_seeds", "reserved_all_decisions"):
            raise ValueError("Non-reserved cohort in evaluation")
    result = {
        "reserved_cohorts": [item["cohort"] for item in diagnostics],
        "informative_decisions": sum(item.get("informative_decisions", 0)
                                     for item in diagnostics),
        "retrospective_only": True,
        "promote": False,
        "reason": "Prospective full-game paired holdout evidence not supplied",
    }
    if prospective is not None:
        required = ("reserved_decks", "reserved_seeds", "paired_games",
                    "wins_delta", "regressions", "replicated")
        if not all(key in prospective for key in required):
            raise ValueError("Incomplete prospective evidence")
        result["retrospective_only"] = False
        result["promote"] = bool(
            prospective["reserved_decks"] and prospective["reserved_seeds"]
            and prospective["paired_games"] >= 320
            and prospective["wins_delta"] > 0
            and prospective["regressions"] == 0
            and prospective["replicated"])
        result["reason"] = ("Gate criteria met; human review still required"
                            if result["promote"] else "Insufficient prospective improvement")
    return result
