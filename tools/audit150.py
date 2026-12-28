"""Audit completed paired runs from JSON only. No policy selection or tuning."""
from collections import Counter
from itertools import combinations
import json
from math import comb
from pathlib import Path


def check(value, reason):
    if not value:
        raise ValueError(reason)


def audit(report, stage):
    if stage == 149:
        check(report.get("complete") is True, "Partial replication")
    summary, rows = report["summary"], report["rows"]
    cohort = summary["cohort"]
    check(len(set(cohort)) == len(cohort) == 8, "Invalid cohort")
    fresh = summary.get("new_signatures", 0)
    check(0 <= fresh <= 8, "Invalid fresh count")
    pairs = [(i, j) for i, j in combinations(range(8), 2) if not fresh or i < fresh]
    check(len(rows) == 2 * len(pairs), "Incomplete panel")
    seeds, decks, margins = set(), {}, []
    totals = Counter()
    for k, (i, j) in enumerate(pairs):
        margin = 0
        for side, (a, b) in enumerate(((i, j), (j, i))):
            row = rows[2*k+side]
            for idx, field in ((a, "left"), (b, "right")):
                check(decks.setdefault(idx, row[field]) == row[field], "Seat mismatch")
            start = stage*1000000 + k*1000 + side*200
            check(row["seed"] == start, "Seed mismatch")
            block = set(range(start, start+100))
            check(not seeds & block, "Repeated seeds")
            seeds.update(block)
            gains, losses = set(), set()
            seen = set()
            for event in row["changed"]:
                seed = event["seed"]
                check(seed in block and seed not in seen, "Invalid changed seed")
                seen.add(seed)
                before, after = event["baseline"][0], event["outcome"]
                check(before in ("left","right","draw") and after in ("left","right","draw"),
                      "Unknown outcome")
                check(event["record"]["events"], "Missing intervention")
                if before != after:
                    totals[before + "_to_" + after] += 1
                    if after == "left":
                        gains.add(seed)
                    if before == "left":
                        losses.add(seed)
            check(sorted(gains) == sorted(row["gains"]) and sorted(losses) == sorted(row["losses"]),
                  "Outcome mismatch")
            delta = len(gains) - len(losses)
            check(delta == row["delta"] == row["trial_wins"] - row["baseline_wins"], "Delta mismatch")
            check(len(seen) == row["changed_games"], "Changed games mismatch")
            for key in ("baseline_wins", "trial_wins", "changed_games"):
                totals[key] += row[key]
            totals["gains"] += len(gains)
            totals["losses"] += len(losses)
            margin += delta
        margins.append(margin)
    check(len(seeds) == summary["games_per_arm"], "Incomplete games")
    totals["regressions"] = sum(m < 0 for m in margins)
    for key in ("gains","losses","changed_games","baseline_wins","trial_wins","regressions"):
        check(totals[key] == summary[key], "Summary mismatch " + key)
    g, l = totals["gains"], totals["losses"]
    n = g + l
    p = min(1., 2*sum(comb(n,k) for k in range(min(g,l)+1))/(2**n))
    return dict(stage=stage, pairs=len(seeds), delta_pp=100*(g-l)/len(seeds),
                exact_p=p, improved=sum(m>0 for m in margins), tied=margins.count(0),
                worst=min(margins), best=max(margins), net_excluding_best=g-l-max(margins),
                **totals)


def compare(first, second):
    a, b = first["summary"], second["summary"]
    check(a["catalog_sha256"] == b["catalog_sha256"] and a["mode"] == b["mode"],
          "Incompatible runs")
    check(b["previous_cohort"] == a["cohort"], "Prior panel mismatch")
    overlap = len(set(a["cohort"]) & set(b["cohort"]))
    check(overlap == 8-b["new_signatures"], "Deck overlap mismatch")
    return dict(shared_decks=overlap, runs=[audit(first,148), audit(second,149)])


if __name__ == "__main__":
    data = compare(*(json.loads(Path(f"reports/{s}/point_mobility{s}.json").read_text())
                     for s in (148,149)))
    print("AUDIT150", json.dumps(data))
    Path("audit150.json").write_text(json.dumps(data, indent=2))
