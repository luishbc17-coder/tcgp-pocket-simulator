"""Paired mobility validation, stages 161–165. No automatic policy changes."""
from collections import Counter
import json
from pathlib import Path
from random import Random
import sys

from tools.audit150 import compare, check

ALPHA = .05
MAX_DROP_PP = 2.0
SAMPLES = 10000


def clustered(margins):
    """Keep both seat orders together. Each matchup contains 200 pairs."""
    check(len(margins) == 28, "Expected 28 balanced matchups")
    distribution = Counter({0: 1})
    for m in margins:
        updated = Counter()
        for total, count in distribution.items():
            updated[total + m] += count
            updated[total - m] += count
        distribution = updated
    observed = abs(sum(margins))
    p = sum(n for s, n in distribution.items() if abs(s) >= observed) / 2**len(margins)
    rng = Random(161)
    boot = sorted(sum(rng.choices(margins, k=28))/56 for _ in range(SAMPLES))
    return dict(matchup_p=p, matchup_ci95_pp=[boot[249], boot[9749]],
                worst_pp=min(margins)/2, matchup_deltas_pp=[m/2 for m in margins])


def validate_rows(report, result):
    rows = report["rows"]
    summary = report["summary"]
    check(abs(summary["delta_pp"] - result["delta_pp"]) < 1e-9, "Reported delta mismatch")
    check(summary["promoted"] is False, "Expected unpromoted candidate")
    for row in rows:
        for field in ("baseline_wins", "trial_wins"):
            check(type(row[field]) is int and 0 <= row[field] <= 100, "Invalid wins")
        check(len(row["losses"]) <= row["baseline_wins"] <= 100-len(row["gains"]),
              "Impossible paired counts")
        for key in ("gains","losses"):
            check(len(row[key]) == len(set(row[key])), "Duplicate seed")
    margins = [a["delta"]+b["delta"] for a,b in zip(rows[::2],rows[1::2])]
    return clustered(margins)


def reasons(metrics):
    rules = [
        ("positive_gain", metrics["delta_pp"] > 0),
        ("exact_pairs", metrics["exact_p"] < ALPHA),
        ("matchup_sign_flip", metrics["matchup_p"] < ALPHA),
        ("positive_cluster_interval", metrics["matchup_ci95_pp"][0] > 0),
        ("material_regression", metrics["worst_pp"] > -MAX_DROP_PP),
        ("gain_without_best", metrics["net_excluding_best"] > 0),
    ]
    return [label for label, passed in rules if not passed]


def evaluate(first, second):
    data = compare(first, second)
    check(data["shared_decks"] == 0, "Independent panel required")
    check(second["summary"]["source_run_148"] == 52306861158, "Unexpected original run")
    check(second["summary"]["seed_base"] == 149000000, "Unexpected replication seeds")
    for report, result in zip((first, second), data["runs"]):
        result.update(validate_rows(report, result))
        result["failed_criteria"] = reasons(result)
    data["eligible_for_review"] = all(not r["failed_criteria"] for r in data["runs"])
    data["thresholds"] = dict(alpha=ALPHA, max_drop_pp=MAX_DROP_PP, samples=SAMPLES)
    data["promoted"] = False
    return data


if __name__ == "__main__":
    data = evaluate(*(json.loads(Path(f"reports/{s}/point_mobility{s}.json").read_text())
                      for s in (148,149)))
    Path("gate165.json").write_text(json.dumps(data, indent=2))
    for r in data["runs"]:
        print("GATE165", r["stage"], r["delta_pp"], r["matchup_ci95_pp"],
              r["matchup_p"], r["failed_criteria"])
    print("ELIGIBLE_FOR_REVIEW", data["eligible_for_review"])
    if "--require-eligible" in sys.argv and not data["eligible_for_review"]:
        raise SystemExit(1)
